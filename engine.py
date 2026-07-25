"""
Основная логика автоответчика, вынесенная в переиспользуемый класс,
чтобы её мог использовать и main.py (консоль), и gui.py (окно).
"""
import json
import queue
import threading
import time
from pathlib import Path

import numpy as np
import soundcard as sc
import soundfile as sf
from scipy.signal import resample_poly
from rapidfuzz import fuzz
from vosk import Model, KaldiRecognizer


def resolve_speaker(name):
    if name is None:
        return sc.default_speaker()
    for s in sc.all_speakers():
        if name.lower() in s.name.lower():
            return s
    raise RuntimeError(f"Устройство вывода '{name}' не найдено. Запусти list_devices.py")


def resolve_playback_speaker(name):
    for s in sc.all_speakers():
        if name.lower() in s.name.lower():
            return s
    raise RuntimeError(
        f"Виртуальное устройство '{name}' не найдено. "
        "Убедись, что VB-CABLE установлен и имя в настройках совпадает "
        "(запусти list_devices.py)."
    )


class AutoResponder:
    """Инкапсулирует захват звука, распознавание и проигрывание ответа.

    settings — объект с атрибутами: LOOPBACK_SPEAKER_NAME, VIRTUAL_MIC_PLAYBACK_NAME,
    VOSK_MODEL_PATH, SAMPLE_RATE, NAME_VARIANTS, MATCH_THRESHOLD, COOLDOWN_SECONDS,
    RESPONSE_WAV_PATH.

    Коллбэки (необязательные):
      on_log(text)             — любая диагностическая строка
      on_partial(text)         — текущий частично распознанный текст (для живого отображения)
      on_trigger(variant, score, text) — сработал триггер по имени
      on_play(device_name)     — начали проигрывать ответ
      on_error(exc)            — исключение в одном из фоновых потоков
      on_stopped()             — поток распознавания полностью завершился
    """

    def __init__(self, settings, on_log=None, on_partial=None, on_trigger=None,
                 on_play=None, on_error=None, on_stopped=None):
        self.settings = settings
        self.on_log = on_log or (lambda *a: None)
        self.on_partial = on_partial or (lambda *a: None)
        self.on_trigger = on_trigger or (lambda *a: None)
        self.on_play = on_play or (lambda *a: None)
        self.on_error = on_error or (lambda *a: None)
        self.on_stopped = on_stopped or (lambda: None)

        self._audio_queue: "queue.Queue[np.ndarray]" = queue.Queue()
        self._stop_event = threading.Event()
        self._last_trigger_time = 0.0
        self._cap_thread = None
        self._rec_thread = None

    @property
    def is_running(self):
        return self._rec_thread is not None and self._rec_thread.is_alive()

    def start(self):
        if self.is_running:
            return
        self._stop_event.clear()
        self._audio_queue = queue.Queue()
        self._last_trigger_time = 0.0

        loopback_speaker = resolve_speaker(self.settings.LOOPBACK_SPEAKER_NAME)
        self.on_log(f"[INFO] Слушаю вывод: {loopback_speaker.name}")

        self._cap_thread = threading.Thread(
            target=self._capture_loop, args=(loopback_speaker,), daemon=True
        )
        self._rec_thread = threading.Thread(target=self._run_recognize, daemon=True)
        self._cap_thread.start()
        self._rec_thread.start()

    def stop(self):
        self._stop_event.set()

    def wait(self, timeout=None):
        """Блокирует вызывающий поток, пока распознавание не остановится."""
        if self._rec_thread is not None:
            self._rec_thread.join(timeout=timeout)

    def play_test(self):
        """Проигрывает response.wav сразу, без ожидания триггера (для проверки из GUI)."""
        self._play_response()

    def _capture_loop(self, loopback_speaker):
        try:
            mic = sc.get_microphone(id=loopback_speaker.id, include_loopback=True)
            block_size = 4000
            with mic.recorder(samplerate=48000, channels=1, blocksize=block_size) as rec:
                while not self._stop_event.is_set():
                    data = rec.record(numframes=block_size)
                    self._audio_queue.put(data[:, 0])
        except Exception as exc:
            self.on_error(exc)
            self._stop_event.set()

    def _run_recognize(self):
        try:
            self._recognize_loop()
        except Exception as exc:
            self.on_error(exc)
        finally:
            self._stop_event.set()
            if self._cap_thread is not None:
                self._cap_thread.join(timeout=2)
            self.on_log("[STOP] Остановлено.")
            self.on_stopped()

    def _recognize_loop(self):
        model_path = Path(self.settings.VOSK_MODEL_PATH)
        if not model_path.exists():
            raise RuntimeError(
                f"Модель Vosk не найдена по пути '{model_path}'. "
                "Скачай её с https://alphacephei.com/vosk/models и распакуй рядом со скриптом."
            )

        model = Model(str(model_path))
        recognizer = KaldiRecognizer(model, self.settings.SAMPLE_RATE)
        recognizer.SetWords(False)

        self.on_log("[OK] Слушаю системный звук...")

        while not self._stop_event.is_set():
            try:
                block = self._audio_queue.get(timeout=1)
            except queue.Empty:
                continue

            resampled = resample_poly(block, up=1, down=3)
            pcm16 = (np.clip(resampled, -1.0, 1.0) * 32767).astype(np.int16)

            if recognizer.AcceptWaveform(pcm16.tobytes()):
                text = json.loads(recognizer.Result()).get("text", "")
            else:
                text = json.loads(recognizer.PartialResult()).get("partial", "")
                if text:
                    self.on_partial(text)
                continue

            if not text:
                continue

            self.on_partial("")
            self._check_name_match(text)

    def _check_name_match(self, text: str):
        now = time.time()
        if now - self._last_trigger_time < self.settings.COOLDOWN_SECONDS:
            return

        best_score = 0
        best_variant = None
        for variant in self.settings.NAME_VARIANTS:
            score = fuzz.partial_ratio(variant.lower(), text.lower())
            if score > best_score:
                best_score = score
                best_variant = variant

        if best_score >= self.settings.MATCH_THRESHOLD:
            self.on_log(f"[TRIGGER] Услышал похоже на '{best_variant}' ({best_score}%) во фразе: \"{text}\"")
            self.on_trigger(best_variant, best_score, text)
            self._last_trigger_time = now
            self._play_response()
        else:
            self.on_log(f"[...] \"{text}\"")

    def _play_response(self):
        speaker = resolve_playback_speaker(self.settings.VIRTUAL_MIC_PLAYBACK_NAME)
        data, samplerate = sf.read(self.settings.RESPONSE_WAV_PATH, dtype="float32", always_2d=True)
        self.on_log(f"[PLAY] Проигрываю ответ в '{speaker.name}'")
        self.on_play(speaker.name)
        speaker.play(data, samplerate=samplerate)
