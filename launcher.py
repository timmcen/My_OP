# -*- coding: utf-8 -*-
"""
launcher.py - Главный универсальный лаунчер для студии книги Джона Оустерхаута.
Гарантированно работает без ошибок кодировок cmd.exe и PowerShell на любых версиях Windows!
"""

import sys
import os
import subprocess
import time
import webbrowser
import urllib.request
import json

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE_DIR)

# Автоматическая проверка и доустановка зависимостей при запуске на новом ПК
def ensure_dependencies():
    missing = []
    for module_name, pip_name in [("reportlab", "reportlab"), ("fitz", "pymupdf"), ("PIL", "pillow")]:
        try:
            __import__(module_name)
        except ImportError:
            missing.append(pip_name)
    if missing:
        print("=" * 64)
        print(f"[Настройка] Обнаружен первый запуск на новом ПК.")
        print(f"Устанавливаю необходимые библиотеки: {', '.join(missing)}...")
        print("=" * 64)
        try:
            subprocess.check_call([sys.executable, "-m", "pip", "install"] + missing)
            print("[Настройка] Все библиотеки успешно установлены!\n")
        except Exception as e:
            print(f"[Внимание] Не удалось автоматически установить через pip: {e}\n")

ensure_dependencies()

# Настройка переменных окружения для моделей
os.environ["OLLAMA_MODELS"] = os.environ.get("OLLAMA_MODELS", "D:\\Ollama\\models")

def clear_screen():
    os.system('cls' if os.name == 'nt' else 'clear')

def check_ollama_running():
    try:
        req = urllib.request.Request("http://localhost:11434/api/version")
        with urllib.request.urlopen(req, timeout=2) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            return True, data.get('version', 'unknown')
    except Exception:
        return False, None

def ensure_model_exists(model_name="qwen2.5:3b"):
    try:
        req = urllib.request.Request("http://localhost:11434/api/tags")
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            models = [m.get('name') for m in data.get('models', [])]
            if any(model_name in m for m in models):
                return True
    except Exception:
        return False

    print(f"\n[ИИ] Модель {model_name} ещё не найдена на этом ПК.")
    ans = input(f"Скачать модель {model_name} (~1.8 ГБ) из интернета сейчас? (Y/n): ").strip().lower()
    if ans != 'n':
        print(f"Загрузка модели {model_name} (это займет 2-3 минуты)...")
        ollama_exe = r"D:\Ollama\ollama.exe" if os.path.exists(r"D:\Ollama\ollama.exe") else "ollama"
        subprocess.run([ollama_exe, "pull", model_name], env=os.environ)
        return True
    return False

def ensure_ollama_running():
    running, ver = check_ollama_running()
    if running:
        print(f"[Ollama] Сервер активен (версия {ver})")
        ensure_model_exists()
        return True

    ollama_exe = r"D:\Ollama\ollama.exe"
    if not os.path.exists(ollama_exe):
        ollama_exe = "ollama"

    print("[Ollama] Локальный сервер не запущен. Запускаю в фоновом режиме...")
    try:
        subprocess.Popen(
            [ollama_exe, "serve"],
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=os.environ
        )
        for _ in range(10):
            time.sleep(1)
            running, ver = check_ollama_running()
            if running:
                print(f"[Ollama] Сервер успешно запущен (версия {ver})")
                ensure_model_exists()
                return True
    except Exception as e:
        print(f"[Ollama] Не удалось автоматически запустить: {e}")

    return False

def check_docker_running():
    try:
        res = subprocess.run(["docker", "ps"], capture_output=True, text=True, timeout=5)
        return (res.returncode == 0)
    except Exception:
        return False

def start_docker_desktop():
    paths = [
        r"C:\Program Files\Docker\Docker\Docker Desktop.exe",
        r"C:\Program Files (x86)\Docker\Docker\Docker Desktop.exe"
    ]
    for p in paths:
        if os.path.exists(p):
            print(f"[Docker] Запуск Docker Desktop ({p})...")
            try:
                subprocess.Popen([p])
                return True
            except Exception:
                pass
    return False

def check_ai_ready():
    from local_llm import load_ai_config
    cfg = load_ai_config()
    provider = cfg.get("provider", "gigachat")
    if cfg.get("gigachat_api_key") and (provider == "gigachat" or not cfg.get("groq_api_key")):
        print("[ИИ] Подключен Сбер GigaChat (Российская нейросеть) 🟢")
        return True
    if cfg.get("groq_api_key") and cfg.get("groq_api_key").startswith("gsk_"):
        print(f"[ИИ] Подключено облако Groq Cloud ({cfg.get('groq_model', 'qwen/qwen3.8-27b')}) ⚡")
        return True
    return ensure_ollama_running()

def open_browser_window(url="http://localhost:8080"):
    time.sleep(1.5)
    # 1. Пробуем режим приложения Edge (без лишних рамок)
    edge_paths = [
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
    ]
    for ep in edge_paths:
        if os.path.exists(ep):
            try:
                subprocess.Popen([ep, f"--app={url}", "--window-size=1420,920"])
                return
            except Exception:
                pass

    # 2. Пробуем режим приложения Chrome
    chrome_paths = [
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]
    for cp in chrome_paths:
        if os.path.exists(cp):
            try:
                subprocess.Popen([cp, f"--app={url}", "--window-size=1420,920"])
                return
            except Exception:
                pass

    # 3. Браузер по умолчанию
    webbrowser.open(url)

def run_web_studio():
    print("\n[1/3] Проверка подключения ИИ...")
    check_ai_ready()

    print("[2/3] Открытие окна приложения...")
    import threading
    t = threading.Thread(target=open_browser_window, args=("http://localhost:8080",))
    t.daemon = True
    t.start()

    print("[3/3] Запуск веб-сервера студии (http://localhost:8080)...")
    print("Для остановки нажмите Ctrl+C в этом окне.\n")
    import web_app
    web_app.run_server()

def run_docker_studio():
    print("\n[1/4] Проверка Docker...")
    if not check_docker_running():
        print("[Docker] Демон Docker не отвечает. Пытаюсь запустить Docker Desktop...")
        start_docker_desktop()
        print("Ожидание запуска Docker daemon (до 40 сек)...", end="", flush=True)
        ready = False
        for _ in range(20):
            time.sleep(2)
            print(".", end="", flush=True)
            if check_docker_running():
                ready = True
                break
        print()

        if not ready:
            print("\n[Внимание] Docker Desktop ещё загружается или не запущен.")
            print("Вы можете открыть Docker Desktop вручную через меню 'Пуск',")
            print("либо запустить веб-студию прямо сейчас без Docker (вариант 1).")
            ans = input("\nЗапустить студию прямо сейчас без ожидания Docker? (Y/n): ").strip().lower()
            if ans != 'n':
                run_web_studio()
            return

    print("[2/4] Docker готов к работе!")
    print("\nВыберите конфигурацию Docker:")
    print(" [1] Быстрый запуск (Студия в Docker + существующий Ollama на диске D:)")
    print(" [2] Полный изолированный стек (Студия + отдельный контейнер Ollama)")
    mode = input("\nВаш выбор (1 или 2, Enter=1): ").strip()

    compose_file = "docker-compose.standalone.yml" if mode != "2" else "docker-compose.yml"
    print(f"\n[3/4] Сборка и запуск контейнеров ({compose_file})...")
    
    cmd = ["docker", "compose", "-f", compose_file, "up", "-d", "--build"]
    ret = subprocess.run(cmd)

    if ret.returncode == 0:
        print("\n[4/4] Контейнеры успешно запущены!")
        print("Открываю http://localhost:8080 в браузере...")
        time.sleep(1.5)
        webbrowser.open("http://localhost:8080")
        print("\nСтудия доступна по адресу: http://localhost:8080")
        print("Для остановки контейнеров выполните команду: docker compose down")
    else:
        print("\n[Ошибка] Не удалось запустить docker compose.")
    
    input("\nНажмите Enter для возврата в меню...")

def run_desktop_gui():
    print("\n[1/2] Проверка подключения ИИ...")
    check_ai_ready()
    print("[2/2] Запуск графического окна PySide6...")
    subprocess.run([sys.executable, "app_gui.py"])

def check_ai_status():
    print("\n--- Проверка статуса локальной нейросети ---")
    running, ver = check_ollama_running()
    if not running:
        print("Статус: Оффлайн (сервер не запущен)")
        ans = input("Запустить сервер Ollama сейчас? (y/N): ").strip().lower()
        if ans == 'y':
            ensure_ollama_running()
    else:
        print(f"Статус: Онлайн (Ollama v{ver})")
        try:
            req = urllib.request.Request("http://localhost:11434/api/tags")
            with urllib.request.urlopen(req, timeout=3) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                models = data.get('models', [])
                print(f"Установленные модели ({len(models)}):")
                for m in models:
                    size_gb = round(m.get('size', 0) / (1024**3), 2)
                    print(f"  • {m.get('name')} ({size_gb} ГБ)")
        except Exception as e:
            print(f"Ошибка получения списка моделей: {e}")
    input("\nНажмите Enter для возврата в меню...")

def main():
    if "--web" in sys.argv:
        run_web_studio()
        return
    elif "--docker" in sys.argv:
        run_docker_studio()
        return
    elif "--gui" in sys.argv:
        run_desktop_gui()
        return
    elif "--share" in sys.argv:
        import share_online
        share_online.main()
        return

    while True:
        clear_screen()
        print("=" * 64)
        print("   Ousterhout Book Studio | Философия проектирования ПО")
        print("=" * 64)
        print()
        print(" [1] Запустить Веб-студию в браузере (Рекомендуется)")
        print(" [2] Запустить через Docker (docker-compose)")
        print(" [3] Запустить настольное окно (PySide6 GUI)")
        print(" [4] Проверить статус нейросети Ollama (qwen2.5:3b)")
        print(" [5] 🌐 Создать публичную онлайн-ссылку (для показа на парах)")
        print(" [0] Выход")
        print()
        
        choice = input("Выберите действие (1-5, Enter=1): ").strip()
        if choice == "" or choice == "1":
            run_web_studio()
            break
        elif choice == "2":
            run_docker_studio()
        elif choice == "3":
            run_desktop_gui()
            break
        elif choice == "4":
            check_ai_status()
        elif choice == "5":
            import share_online
            share_online.main()
            break
        elif choice == "0":
            break
            break
        elif choice == "2":
            run_docker_studio()
        elif choice == "3":
            run_desktop_gui()
            break
        elif choice == "4":
            check_ai_status()
        elif choice == "0":
            break

if __name__ == "__main__":
    main()
