"""
Steam Network Activity Monitor - Main Controller
Основной цикл мониторинга с накоплением данных и генерацией отчётов.
"""

import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from steam_env import get_steam_path, get_library_paths, get_game_name
from monitor_logic import (
    DownloadInfo,
    get_content_log_path,
    tail_read,
    parse_download_info,
    check_steam_running,
)


@dataclass
class SessionStats:
    """Статистика сессии мониторинга для одной игры."""
    game_name: str
    speeds: list[float] = field(default_factory=list)
    total_bytes: int = 0
    
    @property
    def avg_speed(self) -> float:
        """Средняя скорость загрузки в МБ/с."""
        if not self.speeds:
            return 0.0
        return sum(self.speeds) / len(self.speeds)
    
    @property
    def peak_speed(self) -> float:
        """Пиковая скорость загрузки в МБ/с."""
        if not self.speeds:
            return 0.0
        return max(self.speeds)
    
    @property
    def total_downloaded_mb(self) -> float:
        """Общий объём загруженных данных в МБ (оценка по скорости)."""
        # Каждое измерение = 1 минута
        return sum(self.speeds) * 60  # speed * time


class SteamMonitor:
    """Основной класс мониторинга Steam."""
    
    ITERATIONS = 5  # Количество итераций
    INTERVAL = 60   # Интервал между измерениями (секунды)
    RETRY_DELAY = 10  # Задержка при ошибке (секунды)
    
    def __init__(self):
        self.steam_path: Optional[Path] = None
        self.library_paths: list[Path] = []
        self.stats: dict[str, SessionStats] = {}  # game_name -> stats
        self.history_file = Path("history.log")
    
    def initialize(self) -> bool:
        """
        Инициализация: поиск Steam и библиотек.
        
        Returns:
            True, если инициализация успешна.
        """
        self.steam_path = get_steam_path()
        
        if self.steam_path is None:
            return False
        
        self.library_paths = get_library_paths(self.steam_path)
        return True
    
    def resolve_game_name(self, app_id: str) -> str:
        """Получает название игры по AppID."""
        return get_game_name(app_id, self.library_paths)
    
    def wait_for_steam(self) -> bool:
        """
        Ожидает, пока Steam станет доступен.
        
        Returns:
            True, если Steam найден.
        """
        max_attempts = 6  # 1 минута максимум
        
        for attempt in range(max_attempts):
            if self.initialize():
                return True
            
            self._print_warning(
                f"Steam не найден. Повторная попытка через {self.RETRY_DELAY} сек... "
                f"({attempt + 1}/{max_attempts})"
            )
            time.sleep(self.RETRY_DELAY)
        
        return False
    
    def wait_for_log(self) -> Optional[Path]:
        """
        Ожидает появления файла логов.
        
        Returns:
            Путь к файлу лога или None.
        """
        if self.steam_path is None:
            return None
        
        log_path = get_content_log_path(self.steam_path)
        max_attempts = 6
        
        for attempt in range(max_attempts):
            if log_path.exists():
                return log_path
            
            # Проверяем, запущен ли Steam
            if not check_steam_running():
                self._print_warning(
                    f"Steam не запущен. Ожидание {self.RETRY_DELAY} сек... "
                    f"({attempt + 1}/{max_attempts})"
                )
            else:
                self._print_warning(
                    f"Файл логов не найден: {log_path}. "
                    f"Ожидание {self.RETRY_DELAY} сек... ({attempt + 1}/{max_attempts})"
                )
            
            time.sleep(self.RETRY_DELAY)
        
        return None
    
    def collect_sample(self, log_path: Path) -> Optional[DownloadInfo]:
        """
        Собирает одну выборку данных.
        
        Args:
            log_path: Путь к файлу лога.
            
        Returns:
            DownloadInfo или None.
        """
        lines = tail_read(log_path, 200)
        
        if not lines:
            return None
        
        info = parse_download_info(lines, self.resolve_game_name)
        return info
    
    def update_stats(self, info: DownloadInfo) -> None:
        """
        Обновляет статистику сессии.
        
        Args:
            info: Информация о загрузке.
        """
        game = info.game_name
        
        if game not in self.stats:
            self.stats[game] = SessionStats(game_name=game)
        
        self.stats[game].speeds.append(info.speed_mbps)
        self.stats[game].total_bytes += info.bytes_downloaded
    
    def print_status(self, info: Optional[DownloadInfo], iteration: int) -> None:
        """
        Выводит текущий статус в консоль.
        
        Args:
            info: Информация о загрузке.
            iteration: Номер итерации (1-based).
        """
        timestamp = datetime.now().strftime("%H:%M:%S")
        
        if info is None:
            print(f"[{timestamp}] Итерация {iteration}/{self.ITERATIONS}: "
                  f"Нет активных загрузок")
        else:
            print(f"[{timestamp}] Итерация {iteration}/{self.ITERATIONS}: {info}")
    
    def generate_report(self) -> str:
        """
        Генерирует финальный отчёт.
        
        Returns:
            Текст отчёта.
        """
        lines = [
            "",
            "=" * 70,
            f"  ОТЧЁТ О СЕССИИ МОНИТОРИНГА STEAM",
            f"  Время: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "=" * 70,
            "",
        ]
        
        if not self.stats:
            lines.append("  Активные загрузки не обнаружены за время сессии.")
        else:
            # Заголовок таблицы
            lines.append(f"  {'Игра':<35} {'Средняя':<12} {'Пиковая':<12} {'Загружено':<15}")
            lines.append(f"  {'':<35} {'скорость':<12} {'скорость':<12} {'(оценка)':<15}")
            lines.append("  " + "-" * 66)
            
            for game_name, stats in self.stats.items():
                # Сокращаем название игры если слишком длинное
                display_name = game_name[:32] + "..." if len(game_name) > 35 else game_name
                
                lines.append(
                    f"  {display_name:<35} "
                    f"{stats.avg_speed:>8.2f} MB/s "
                    f"{stats.peak_speed:>8.2f} MB/s "
                    f"{stats.total_downloaded_mb:>10.1f} MB"
                )
            
            lines.append("  " + "-" * 66)
            
            # Итоги
            total_avg = sum(s.avg_speed for s in self.stats.values())
            total_peak = max((s.peak_speed for s in self.stats.values()), default=0)
            total_mb = sum(s.total_downloaded_mb for s in self.stats.values())
            
            lines.append(
                f"  {'ИТОГО':<35} "
                f"{total_avg:>8.2f} MB/s "
                f"{total_peak:>8.2f} MB/s "
                f"{total_mb:>10.1f} MB"
            )
        
        lines.extend(["", "=" * 70, ""])
        
        return "\n".join(lines)
    
    def save_report(self, report: str) -> None:
        """
        Сохраняет отчёт в history.log.
        
        Args:
            report: Текст отчёта.
        """
        try:
            with open(self.history_file, "a", encoding="utf-8") as f:
                f.write(report)
                f.write("\n")
            print(f"Отчёт сохранён в: {self.history_file.absolute()}")
        except OSError as e:
            self._print_warning(f"Не удалось сохранить отчёт: {e}")
    
    def run(self) -> None:
        """Запускает основной цикл мониторинга."""
        print("\n" + "=" * 50)
        print("  STEAM NETWORK ACTIVITY MONITOR")
        print("=" * 50 + "\n")
        
        # Инициализация
        print("Поиск Steam...")
        if not self.wait_for_steam():
            self._print_error("Steam не найден. Завершение работы.")
            return
        
        print(f"Steam найден: {self.steam_path}")
        print(f"Библиотек найдено: {len(self.library_paths)}")
        
        # Ждём файл логов
        print("\nПроверка файла логов...")
        log_path = self.wait_for_log()
        
        if log_path is None:
            self._print_error("Файл логов не найден. Завершение работы.")
            return
        
        print(f"Файл логов: {log_path}")
        print(f"\nНачинаю мониторинг ({self.ITERATIONS} итераций по {self.INTERVAL} сек)...\n")
        print("-" * 50)
        
        # Основной цикл
        for i in range(self.ITERATIONS):
            info = self.collect_sample(log_path)
            
            if info:
                self.update_stats(info)
            
            self.print_status(info, i + 1)
            
            # Не ждём после последней итерации
            if i < self.ITERATIONS - 1:
                time.sleep(self.INTERVAL)
        
        print("-" * 50)
        
        # Генерация и вывод отчёта
        report = self.generate_report()
        print(report)
        self.save_report(report)
    
    @staticmethod
    def _print_warning(message: str) -> None:
        """Выводит предупреждение."""
        print(f"ПРЕДУПРЕЖДЕНИЕ: {message}")
    
    @staticmethod
    def _print_error(message: str) -> None:
        """Выводит ошибку."""
        print(f"ОШИБКА: {message}")


def main() -> None:
    """Точка входа."""
    try:
        monitor = SteamMonitor()
        monitor.run()
    except KeyboardInterrupt:
        print("\n\nМониторинг прерван пользователем.")
        sys.exit(0)
    except Exception as e:
        print(f"\n Непредвиденная ошибка: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
