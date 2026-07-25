"""
Графический интерфейс для zoomark: настройка устройств, вариантов имени,
порога срабатывания и файла ответа без ручного редактирования config.py,
плюс кнопка Старт/Стоп и живой лог распознавания.

Запуск:
    python gui.py
"""
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import soundcard as sc
import soundfile as sf

import config
from engine import AutoResponder

DEFAULT_SPEAKER_LABEL = "Системный вывод по умолчанию"


class ZoomarkGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("zoomark — авто-ответчик на созвонах")
        self.minsize(640, 560)

        self.responder: AutoResponder | None = None
        self.event_queue: "queue.Queue[tuple]" = queue.Queue()

        self.speakers = []
        self._refresh_devices(initial=True)

        self._build_ui()
        self._load_into_ui(config.load_settings())

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._poll_queue)

    # ---------------------------------------------------------------- UI --

    def _build_ui(self):
        pad = {"padx": 8, "pady": 4}
        root = ttk.Frame(self)
        root.pack(fill="both", expand=True, padx=10, pady=10)

        # --- Устройства ---
        dev_frame = ttk.LabelFrame(root, text="Устройства")
        dev_frame.pack(fill="x", **pad)

        ttk.Label(dev_frame, text="Слушать звук из:").grid(row=0, column=0, sticky="w", **pad)
        self.loopback_var = tk.StringVar()
        self.loopback_combo = ttk.Combobox(
            dev_frame, textvariable=self.loopback_var, state="readonly", width=45
        )
        self.loopback_combo.grid(row=0, column=1, sticky="ew", **pad)

        ttk.Label(dev_frame, text="Играть ответ в:").grid(row=1, column=0, sticky="w", **pad)
        self.playback_var = tk.StringVar()
        self.playback_combo = ttk.Combobox(
            dev_frame, textvariable=self.playback_var, state="readonly", width=45
        )
        self.playback_combo.grid(row=1, column=1, sticky="ew", **pad)

        ttk.Button(dev_frame, text="Обновить список устройств", command=self._on_refresh_devices).grid(
            row=0, column=2, rowspan=2, sticky="ns", **pad
        )
        dev_frame.columnconfigure(1, weight=1)

        # --- Распознавание ---
        rec_frame = ttk.LabelFrame(root, text="Распознавание речи (Vosk)")
        rec_frame.pack(fill="x", **pad)

        ttk.Label(rec_frame, text="Папка модели:").grid(row=0, column=0, sticky="w", **pad)
        self.model_path_var = tk.StringVar()
        ttk.Entry(rec_frame, textvariable=self.model_path_var, width=40).grid(
            row=0, column=1, sticky="ew", **pad
        )
        ttk.Button(rec_frame, text="Обзор...", command=self._browse_model_path).grid(
            row=0, column=2, **pad
        )

        ttk.Label(rec_frame, text="Порог совпадения (0-100):").grid(row=1, column=0, sticky="w", **pad)
        self.threshold_var = tk.IntVar(value=config.MATCH_THRESHOLD)
        ttk.Spinbox(rec_frame, from_=0, to=100, textvariable=self.threshold_var, width=8).grid(
            row=1, column=1, sticky="w", **pad
        )

        ttk.Label(rec_frame, text="Пауза между срабатываниями, сек:").grid(
            row=2, column=0, sticky="w", **pad
        )
        self.cooldown_var = tk.IntVar(value=config.COOLDOWN_SECONDS)
        ttk.Spinbox(rec_frame, from_=1, to=300, textvariable=self.cooldown_var, width=8).grid(
            row=2, column=1, sticky="w", **pad
        )
        rec_frame.columnconfigure(1, weight=1)

        # --- Варианты имени ---
        names_frame = ttk.LabelFrame(root, text="Варианты имени (на что реагировать)")
        names_frame.pack(fill="x", **pad)

        list_row = ttk.Frame(names_frame)
        list_row.pack(fill="x", **pad)
        self.names_listbox = tk.Listbox(list_row, height=4, exportselection=False)
        self.names_listbox.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(list_row, orient="vertical", command=self.names_listbox.yview)
        scroll.pack(side="left", fill="y")
        self.names_listbox.configure(yscrollcommand=scroll.set)

        add_row = ttk.Frame(names_frame)
        add_row.pack(fill="x", **pad)
        self.new_name_var = tk.StringVar()
        entry = ttk.Entry(add_row, textvariable=self.new_name_var)
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<Return>", lambda _e: self._add_name_variant())
        ttk.Button(add_row, text="Добавить", command=self._add_name_variant).pack(side="left", padx=4)
        ttk.Button(add_row, text="Удалить выбранное", command=self._remove_name_variant).pack(
            side="left"
        )

        # --- Ответ ---
        wav_frame = ttk.LabelFrame(root, text="Голосовой ответ")
        wav_frame.pack(fill="x", **pad)
        self.wav_path_var = tk.StringVar()
        ttk.Entry(wav_frame, textvariable=self.wav_path_var).grid(
            row=0, column=0, sticky="ew", **pad
        )
        ttk.Button(wav_frame, text="Обзор...", command=self._browse_wav).grid(row=0, column=1, **pad)
        ttk.Button(wav_frame, text="Прослушать", command=self._preview_wav_locally).grid(
            row=0, column=2, **pad
        )
        ttk.Button(wav_frame, text="Тест в CABLE", command=self._test_play_to_cable).grid(
            row=0, column=3, **pad
        )
        wav_frame.columnconfigure(0, weight=1)

        # --- Управление ---
        control_frame = ttk.Frame(root)
        control_frame.pack(fill="x", **pad)
        self.toggle_button = ttk.Button(control_frame, text="Старт", command=self._on_toggle)
        self.toggle_button.pack(side="left", padx=4)
        self.status_var = tk.StringVar(value="Остановлено")
        ttk.Label(control_frame, textvariable=self.status_var).pack(side="left", padx=8)

        self.live_var = tk.StringVar(value="")
        ttk.Label(control_frame, textvariable=self.live_var, foreground="#555").pack(
            side="left", padx=8
        )

        # --- Лог ---
        log_frame = ttk.LabelFrame(root, text="Журнал")
        log_frame.pack(fill="both", expand=True, **pad)
        self.log_text = tk.Text(log_frame, height=10, state="disabled", wrap="word")
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        log_scroll.pack(side="left", fill="y")
        self.log_text.configure(yscrollcommand=log_scroll.set)

    # ------------------------------------------------------------ devices --

    def _refresh_devices(self, initial=False):
        try:
            self.speakers = sc.all_speakers()
        except Exception as exc:
            if not initial:
                messagebox.showerror("Ошибка", f"Не удалось получить список устройств:\n{exc}")
            self.speakers = []

    def _on_refresh_devices(self):
        current_loopback = self.loopback_var.get()
        current_playback = self.playback_var.get()
        self._refresh_devices()
        self._populate_device_combos()
        if current_loopback in self.loopback_combo["values"]:
            self.loopback_var.set(current_loopback)
        if current_playback in self.playback_combo["values"]:
            self.playback_var.set(current_playback)

    def _populate_device_combos(self):
        names = [s.name for s in self.speakers]
        self.loopback_combo["values"] = [DEFAULT_SPEAKER_LABEL] + names
        self.playback_combo["values"] = names

    # ---------------------------------------------------------- load/save --

    def _load_into_ui(self, settings):
        self._populate_device_combos()

        if settings.LOOPBACK_SPEAKER_NAME is None:
            self.loopback_var.set(DEFAULT_SPEAKER_LABEL)
        else:
            match = self._find_device_name(settings.LOOPBACK_SPEAKER_NAME)
            self.loopback_var.set(match or DEFAULT_SPEAKER_LABEL)

        playback_match = self._find_device_name(settings.VIRTUAL_MIC_PLAYBACK_NAME)
        if playback_match:
            self.playback_var.set(playback_match)
        elif self.playback_combo["values"]:
            self.playback_var.set(self.playback_combo["values"][0])
        else:
            self.playback_var.set(settings.VIRTUAL_MIC_PLAYBACK_NAME)

        self.model_path_var.set(settings.VOSK_MODEL_PATH)
        self.threshold_var.set(settings.MATCH_THRESHOLD)
        self.cooldown_var.set(settings.COOLDOWN_SECONDS)
        self.wav_path_var.set(settings.RESPONSE_WAV_PATH)

        self.names_listbox.delete(0, "end")
        for variant in settings.NAME_VARIANTS:
            self.names_listbox.insert("end", variant)

    def _find_device_name(self, saved_name):
        if not saved_name:
            return None
        for s in self.speakers:
            if saved_name.lower() in s.name.lower():
                return s.name
        return None

    def _collect_settings(self) -> config.Settings:
        loopback_label = self.loopback_var.get()
        loopback_name = None if loopback_label == DEFAULT_SPEAKER_LABEL else loopback_label

        values = {
            "LOOPBACK_SPEAKER_NAME": loopback_name,
            "VIRTUAL_MIC_PLAYBACK_NAME": self.playback_var.get(),
            "VOSK_MODEL_PATH": self.model_path_var.get(),
            "SAMPLE_RATE": config.SAMPLE_RATE,
            "NAME_VARIANTS": list(self.names_listbox.get(0, "end")),
            "MATCH_THRESHOLD": int(self.threshold_var.get()),
            "COOLDOWN_SECONDS": int(self.cooldown_var.get()),
            "RESPONSE_WAV_PATH": self.wav_path_var.get(),
        }
        return config.Settings(values)

    # ------------------------------------------------------------- names --

    def _add_name_variant(self):
        value = self.new_name_var.get().strip()
        if value:
            self.names_listbox.insert("end", value)
            self.new_name_var.set("")

    def _remove_name_variant(self):
        selection = self.names_listbox.curselection()
        for index in reversed(selection):
            self.names_listbox.delete(index)

    # --------------------------------------------------------- browse/wav --

    def _browse_model_path(self):
        path = filedialog.askdirectory(
            title="Выбери папку с моделью Vosk", initialdir=str(Path(__file__).parent)
        )
        if path:
            self.model_path_var.set(path)

    def _browse_wav(self):
        path = filedialog.askopenfilename(
            title="Выбери .wav с ответом",
            initialdir=str(Path(__file__).parent),
            filetypes=[("WAV файлы", "*.wav"), ("Все файлы", "*.*")],
        )
        if path:
            self.wav_path_var.set(path)

    def _preview_wav_locally(self):
        path = self.wav_path_var.get()
        if not path or not Path(path).exists():
            messagebox.showwarning("Нет файла", "Сначала укажи существующий .wav файл.")
            return

        def _play():
            try:
                data, samplerate = sf.read(path, dtype="float32", always_2d=True)
                sc.default_speaker().play(data, samplerate=samplerate)
            except Exception as exc:
                self.event_queue.put(("error", f"Не удалось проиграть файл: {exc}"))

        threading.Thread(target=_play, daemon=True).start()

    def _test_play_to_cable(self):
        try:
            settings = self._collect_settings()
        except ValueError as exc:
            messagebox.showerror("Ошибка настроек", str(exc))
            return
        if not settings.RESPONSE_WAV_PATH or not Path(settings.RESPONSE_WAV_PATH).exists():
            messagebox.showwarning("Нет файла", "Сначала укажи существующий .wav файл.")
            return

        tester = AutoResponder(settings, on_log=lambda text: self.event_queue.put(("log", text)))

        def _play():
            try:
                tester.play_test()
            except Exception as exc:
                self.event_queue.put(("error", f"Тестовое проигрывание не удалось: {exc}"))

        threading.Thread(target=_play, daemon=True).start()

    # ------------------------------------------------------------- start --

    def _on_toggle(self):
        if self.responder is not None and self.responder.is_running:
            self._stop_listening()
        else:
            self._start_listening()

    def _start_listening(self):
        settings = self._collect_settings()

        if not settings.NAME_VARIANTS:
            messagebox.showwarning("Нет вариантов имени", "Добавь хотя бы один вариант имени.")
            return
        if not settings.RESPONSE_WAV_PATH or not Path(settings.RESPONSE_WAV_PATH).exists():
            messagebox.showwarning("Нет файла ответа", "Укажи существующий .wav файл с ответом.")
            return
        if not Path(settings.VOSK_MODEL_PATH).exists():
            messagebox.showerror(
                "Модель не найдена",
                f"Папка модели '{settings.VOSK_MODEL_PATH}' не найдена.\n"
                "Скачай модель на https://alphacephei.com/vosk/models",
            )
            return

        config.save_settings(settings)

        self.responder = AutoResponder(
            settings,
            on_log=lambda text: self.event_queue.put(("log", text)),
            on_partial=lambda text: self.event_queue.put(("partial", text)),
            on_trigger=lambda variant, score, text: self.event_queue.put(
                ("trigger", f"{variant} ({score}%)")
            ),
            on_play=lambda device: self.event_queue.put(("play", device)),
            on_error=lambda exc: self.event_queue.put(("error", str(exc))),
            on_stopped=lambda: self.event_queue.put(("stopped", None)),
        )
        try:
            self.responder.start()
        except Exception as exc:
            messagebox.showerror("Не удалось запустить", str(exc))
            self.responder = None
            return

        self.toggle_button.configure(text="Стоп")
        self.status_var.set("🟢 Слушаю...")

    def _stop_listening(self):
        if self.responder is not None:
            self.responder.stop()
        self.status_var.set("Останавливаюсь...")
        self.toggle_button.configure(state="disabled")

    # -------------------------------------------------------------- loop --

    def _poll_queue(self):
        try:
            while True:
                kind, payload = self.event_queue.get_nowait()
                if kind == "log":
                    self._append_log(payload)
                elif kind == "partial":
                    self.live_var.set(f"...{payload}" if payload else "")
                elif kind == "trigger":
                    self.status_var.set(f"🔵 Сработало: {payload}")
                elif kind == "play":
                    pass
                elif kind == "error":
                    self._append_log(f"[ОШИБКА] {payload}")
                    messagebox.showerror("Ошибка", payload)
                elif kind == "stopped":
                    self.toggle_button.configure(text="Старт", state="normal")
                    self.status_var.set("Остановлено")
                    self.live_var.set("")
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)

    def _append_log(self, text):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", text + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    # ------------------------------------------------------------- close --

    def _on_close(self):
        if self.responder is not None and self.responder.is_running:
            self.responder.stop()
        self.destroy()


if __name__ == "__main__":
    app = ZoomarkGUI()
    app.mainloop()
