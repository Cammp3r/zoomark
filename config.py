"""
Настройки. Значения ниже — дефолты "из коробки".

Проще всего их не трогать руками, а настроить через графический интерфейс:
    python gui.py
Там же можно выбрать устройства из списка, отредактировать варианты имени
и сохранить всё в settings.json — при следующем запуске (в том числе
python main.py) значения подтянутся оттуда автоматически.
"""
import json
from pathlib import Path

SETTINGS_FILE = Path(__file__).parent / "settings.json"

# --- Устройства ---
# Имя устройства, звук С КОТОРОГО нужно слушать (обычно это твои наушники/динамики,
# т.е. дефолтное устройство вывода — Zoom играет звук собеседников именно туда).
# Если оставить None — возьмётся системный default speaker.
LOOPBACK_SPEAKER_NAME = None

# Имя виртуального устройства, куда воспроизводить готовый ответ,
# чтобы Zoom принял это как микрофон. Это "CABLE Input" от VB-CABLE.
VIRTUAL_MIC_PLAYBACK_NAME = "CABLE Input"

# --- Распознавание речи (Vosk) ---
# Скачать модель: https://alphacephei.com/vosk/models
# Для украинского: vosk-model-uk-v3 (или vosk-model-small-uk-v3-small, если нужна модель полегче)
#   — распаковать в папку рядом со скриптом
# Для русского: vosk-model-small-ru-0.22
# Для английского: vosk-model-small-en-us-0.15
VOSK_MODEL_PATH = "vosk-model-uk-v3"

SAMPLE_RATE = 16000  # частота, которую ожидает большинство моделей Vosk

# --- Триггер по имени ---
# Все варианты, как распознавалка может услышать твоё имя (склонения, похожие слова,
# частые ошибки распознавания). Укажи украинские варианты (плюс русские/английские,
# если на созвонах могут звать и так). Чем больше вариантов — тем надёжнее.
NAME_VARIANTS = [
    "єгор",
    "ігор",
    "жора",
    # добавь свои варианты
]

# Порог нечёткого совпадения (0-100). Ниже — больше ложных срабатываний,
# выше — больше пропусков из-за ошибок распознавания.
MATCH_THRESHOLD = 80

# Не реагировать повторно раньше, чем через N секунд после срабатывания
COOLDOWN_SECONDS = 20

# --- Ответ ---
# Путь к заранее записанному .wav с твоим голосовым ответом
# (моно или стерео, любая частота — скрипт сам приведёт к нужной)
RESPONSE_WAV_PATH = "response.wav"

_DEFAULTS = {
    "LOOPBACK_SPEAKER_NAME": LOOPBACK_SPEAKER_NAME,
    "VIRTUAL_MIC_PLAYBACK_NAME": VIRTUAL_MIC_PLAYBACK_NAME,
    "VOSK_MODEL_PATH": VOSK_MODEL_PATH,
    "SAMPLE_RATE": SAMPLE_RATE,
    "NAME_VARIANTS": NAME_VARIANTS,
    "MATCH_THRESHOLD": MATCH_THRESHOLD,
    "COOLDOWN_SECONDS": COOLDOWN_SECONDS,
    "RESPONSE_WAV_PATH": RESPONSE_WAV_PATH,
}


class Settings:
    """Простой контейнер настроек с атрибутным доступом (LOOPBACK_SPEAKER_NAME и т.д.)."""

    def __init__(self, values: dict):
        for key, value in values.items():
            setattr(self, key, value)

    def as_dict(self) -> dict:
        return {key: getattr(self, key) for key in _DEFAULTS}


def load_settings() -> Settings:
    """Загружает настройки: дефолты из этого файла, поверх — settings.json, если есть."""
    values = dict(_DEFAULTS)
    if SETTINGS_FILE.exists():
        try:
            saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            values.update({k: v for k, v in saved.items() if k in _DEFAULTS})
        except (json.JSONDecodeError, OSError):
            pass
    return Settings(values)


def save_settings(settings: "Settings | dict") -> None:
    """Сохраняет настройки в settings.json, чтобы они подхватились при следующем запуске."""
    data = settings.as_dict() if isinstance(settings, Settings) else dict(settings)
    SETTINGS_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
