"""
Слушает системный звук (то, что играет Zoom из динамиков), распознаёт речь
через Vosk, ищет упоминание имени и при совпадении проигрывает заранее
записанный .wav в виртуальный микрофон (VB-CABLE), чтобы Zoom "услышал" ответ.

Проще всего настроить и запустить через графический интерфейс:
    python gui.py

Либо вручную из консоли:
  1. Установи VB-CABLE: https://vb-audio.com/Cable/
  2. В Zoom: Settings -> Audio -> Microphone = "CABLE Output"
  3. Скачай и распакуй модель Vosk (см. config.py -> VOSK_MODEL_PATH)
  4. Запиши response.wav со своей голосовой фразой
  5. pip install -r requirements.txt
  6. python list_devices.py   -- проверь имена устройств в config.py / settings.json
  7. python main.py
"""
import config
from engine import AutoResponder


def main():
    settings = config.load_settings()
    responder = AutoResponder(settings, on_log=print)

    responder.start()
    try:
        while responder.is_running:
            responder.wait(timeout=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        responder.stop()
        responder.wait(timeout=5)


if __name__ == "__main__":
    main()
