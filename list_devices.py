"""
Вспомогательный скрипт: показывает все звуковые устройства,
чтобы найти точные имена для config.py
(в частности — имя устройства вывода по умолчанию и "CABLE Input").
"""
import soundcard as sc

print("=== Устройства воспроизведения (speakers) ===")
for speaker in sc.all_speakers():
    default_mark = " [DEFAULT]" if speaker.id == sc.default_speaker().id else ""
    print(f"- {speaker.name}{default_mark}")

print("\n=== Устройства записи (microphones) ===")
for mic in sc.all_microphones(include_loopback=True):
    print(f"- {mic.name}")

print("\nПодсказка:")
print("  * В качестве LOOPBACK_SPEAKER_NAME укажи имя своего обычного вывода (наушники/динамики) — то, на что играет Zoom.")
print("  * В качестве VIRTUAL_MIC_PLAYBACK_NAME укажи 'CABLE Input' (создаётся VB-CABLE).")
