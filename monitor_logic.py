"""
Monitor Logic Module
Парсинг логов Steam и извлечение информации о загрузках.
"""

import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional


@dataclass
class DownloadInfo:
    """Информация о текущей загрузке."""
    app_id: str
    game_name: str
    status: str  # Downloading, Stalled, Paused, Idle
    speed_mbps: float
    bytes_downloaded: int
    timestamp: datetime = field(default_factory=datetime.now)
    
    def __str__(self) -> str:
        return f"[Игра: {self.game_name} | Статус: {self.status} | Скорость: {self.speed_mbps:.2f} MB/s]"


def convert_to_mbps(bytes_per_sec: int) -> float:
    """
    Конвертирует байты/сек в мегабайты/сек.
    
    Args:
        bytes_per_sec: Скорость в байтах в секунду.
        
    Returns:
        Скорость в МБ/с (мегабайты, не мебибайты).
    """
    return bytes_per_sec / (1024 * 1024)


def tail_read(file_path: Path, lines: int = 200) -> list[str]:
    """
    Эффективное чтение последних строк файла без загрузки всего файла в память.
    
    Args:
        file_path: Путь к файлу.
        lines: Количество строк для чтения с конца.
        
    Returns:
        Список последних строк файла.
    """
    if not file_path.exists():
        return []
    
    try:
        file_size = file_path.stat().st_size
        
        if file_size == 0:
            return []
        
        # Оценка: ~150 байт на строку в логах Steam
        chunk_size = min(file_size, lines * 150)
        
        with open(file_path, "rb") as f:
            # Читаем с конца файла
            f.seek(max(0, file_size - chunk_size))
            content = f.read().decode("utf-8", errors="ignore")
        
        result_lines = content.splitlines()
        
        # Если первая строка неполная (начали читать с середины), отбрасываем её
        if file_size > chunk_size and result_lines:
            result_lines = result_lines[1:]
        
        return result_lines[-lines:]
        
    except (OSError, UnicodeDecodeError):
        return []


def parse_download_info(
    log_lines: list[str],
    game_name_resolver: Optional[callable] = None
) -> Optional[DownloadInfo]:
    """
    Извлекает информацию о текущей загрузке из строк лога.
    
    Steam content_log.txt содержит строки вида:
    - "Downloading depot X, content ..."
    - "Downloading update for app X ..."
    - Speed в различных форматах
    
    Args:
        log_lines: Строки из content_log.txt.
        game_name_resolver: Функция для получения имени игры по AppID.
        
    Returns:
        DownloadInfo или None, если загрузка не обнаружена.
    """
    if not log_lines:
        return None
    
    app_id: Optional[str] = None
    status: str = "Idle"
    speed_bytes: int = 0
    bytes_downloaded: int = 0
    
    # Паттерны для парсинга логов Steam
    patterns = {
        # AppID из строк загрузки
        "app_id": [
            r"AppID\s*[:=]?\s*(\d+)",
            r"app\s+(\d+)",
            r"Downloading.*?(\d{5,})",  # AppID обычно 5+ цифр
            r"Update.*?app\s*(\d+)",
        ],
        # Скорость загрузки
        "speed": [
            r"(\d+(?:\.\d+)?)\s*MB/s",
            r"(\d+(?:\.\d+)?)\s*KB/s",
            r"(\d+(?:\.\d+)?)\s*B/s",
            r"speed[:\s]+(\d+)",
            r"rate[:\s]+(\d+)",
        ],
        # Статус
        "status": [
            r"(Downloading|downloading)",
            r"(Paused|paused|PAUSED)",
            r"(Stalled|stalled|STALLED)",
            r"(Validating|validating)",
            r"(Preallocating|preallocating)",
        ],
        # Загруженные байты
        "bytes": [
            r"downloaded[:\s]+(\d+)",
            r"(\d+)\s*bytes?\s+downloaded",
            r"progress[:\s]+(\d+)",
        ],
    }
    
    # Обрабатываем строки в обратном порядке (свежие данные важнее)
    for line in reversed(log_lines):
        line_lower = line.lower()
        
        # Извлекаем AppID
        if app_id is None:
            for pattern in patterns["app_id"]:
                match = re.search(pattern, line, re.IGNORECASE)
                if match:
                    app_id = match.group(1)
                    break
        
        # Извлекаем статус
        if status == "Idle":
            for pattern in patterns["status"]:
                match = re.search(pattern, line)
                if match:
                    status_raw = match.group(1).lower()
                    status_map = {
                        "downloading": "Downloading",
                        "paused": "Paused",
                        "stalled": "Stalled",
                        "validating": "Validating",
                        "preallocating": "Preallocating",
                    }
                    status = status_map.get(status_raw, "Downloading")
                    break
        
        # Извлекаем скорость
        if speed_bytes == 0:
            for pattern in patterns["speed"]:
                match = re.search(pattern, line, re.IGNORECASE)
                if match:
                    speed_val = float(match.group(1))
                    if "MB/s" in line:
                        speed_bytes = int(speed_val * 1024 * 1024)
                    elif "KB/s" in line:
                        speed_bytes = int(speed_val * 1024)
                    else:
                        speed_bytes = int(speed_val)
                    break
        
        # Извлекаем загруженные байты
        if bytes_downloaded == 0:
            for pattern in patterns["bytes"]:
                match = re.search(pattern, line, re.IGNORECASE)
                if match:
                    bytes_downloaded = int(match.group(1))
                    break
    
    # Если AppID не найден, возвращаем None
    if app_id is None:
        return None
    
    # Получаем название игры
    game_name = f"Unknown ({app_id})"
    if game_name_resolver:
        try:
            game_name = game_name_resolver(app_id)
        except Exception:
            pass
    
    return DownloadInfo(
        app_id=app_id,
        game_name=game_name,
        status=status,
        speed_mbps=convert_to_mbps(speed_bytes),
        bytes_downloaded=bytes_downloaded,
    )


def get_content_log_path(steam_path: Path) -> Path:
    """
    Возвращает путь к файлу content_log.txt.
    
    Args:
        steam_path: Путь к папке Steam.
        
    Returns:
        Путь к файлу лога.
    """
    return steam_path / "logs" / "content_log.txt"


def check_steam_running() -> bool:
    """
    Проверяет, запущен ли Steam.
    
    Returns:
        True, если Steam запущен.
    """
    try:
        import subprocess
        result = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq steam.exe"],
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        return "steam.exe" in result.stdout.lower()
    except Exception:
        return False


if __name__ == "__main__":
    # Тестовый запуск
    from steam_env import get_steam_path
    
    steam = get_steam_path()
    if steam:
        log_path = get_content_log_path(steam)
        print(f"Путь к логу: {log_path}")
        print(f"Лог существует: {log_path.exists()}")
        
        if log_path.exists():
            lines = tail_read(log_path, 50)
            print(f"Последние строки ({len(lines)}):")
            for line in lines[-5:]:
                print(f"  {line}")
    else:
        print("Steam не найден")
    
    print(f"Steam запущен: {check_steam_running()}")
