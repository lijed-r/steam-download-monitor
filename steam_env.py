"""
Steam Environment Module
Работа с путями установки Steam, библиотеками и метаданными игр.
"""

import re
import winreg
from pathlib import Path
from typing import Optional


def get_steam_path() -> Optional[Path]:
    """
    Получает путь установки Steam из системного реестра Windows.
    
    Returns:
        Path к папке Steam или None, если Steam не найден.
    """
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Valve\Steam"
        )
        steam_path, _ = winreg.QueryValueEx(key, "SteamPath")
        winreg.CloseKey(key)
        
        path = Path(steam_path)
        if path.exists():
            return path
        return None
        
    except FileNotFoundError:
        return None
    except OSError:
        return None


def get_library_paths(steam_path: Path) -> list[Path]:
    """
    Сканирует libraryfolders.vdf для получения всех путей библиотек Steam.
    
    Args:
        steam_path: Путь к основной папке Steam.
        
    Returns:
        Список путей к библиотекам Steam (включая основную).
    """
    libraries: list[Path] = []
    
    # Основная библиотека всегда в папке Steam
    main_library = steam_path / "steamapps"
    if main_library.exists():
        libraries.append(main_library)
    
    # Парсинг libraryfolders.vdf для дополнительных библиотек
    vdf_path = steam_path / "steamapps" / "libraryfolders.vdf"
    
    if not vdf_path.exists():
        return libraries
    
    try:
        content = vdf_path.read_text(encoding="utf-8")
        
        # Ищем пути в формате "path"		"D:\\SteamLibrary"
        pattern = r'"path"\s+"([^"]+)"'
        matches = re.findall(pattern, content)
        
        for match in matches:
            # Преобразуем экранированные слэши
            lib_path = Path(match.replace("\\\\", "\\")) / "steamapps"
            if lib_path.exists() and lib_path not in libraries:
                libraries.append(lib_path)
                
    except (OSError, UnicodeDecodeError):
        pass
    
    return libraries


def get_game_name(app_id: str, library_paths: list[Path]) -> str:
    """
    Получает название игры по AppID через чтение .acf файлов.
    
    Args:
        app_id: Идентификатор приложения Steam.
        library_paths: Список путей к библиотекам Steam.
        
    Returns:
        Название игры или "Unknown Game (AppID)" если не найдено.
    """
    for library in library_paths:
        acf_file = library / f"appmanifest_{app_id}.acf"
        
        if not acf_file.exists():
            continue
            
        try:
            content = acf_file.read_text(encoding="utf-8")
            
            # Ищем "name" в ACF файле
            pattern = r'"name"\s+"([^"]+)"'
            match = re.search(pattern, content)
            
            if match:
                return match.group(1)
                
        except (OSError, UnicodeDecodeError):
            continue
    
    return f"Unknown Game ({app_id})"


def get_all_installed_games(library_paths: list[Path]) -> dict[str, str]:
    """
    Получает словарь всех установленных игр.
    
    Args:
        library_paths: Список путей к библиотекам Steam.
        
    Returns:
        Словарь {app_id: game_name}.
    """
    games: dict[str, str] = {}
    
    for library in library_paths:
        try:
            for acf_file in library.glob("appmanifest_*.acf"):
                # Извлекаем AppID из имени файла
                app_id = acf_file.stem.replace("appmanifest_", "")
                
                try:
                    content = acf_file.read_text(encoding="utf-8")
                    pattern = r'"name"\s+"([^"]+)"'
                    match = re.search(pattern, content)
                    
                    if match:
                        games[app_id] = match.group(1)
                        
                except (OSError, UnicodeDecodeError):
                    continue
                    
        except OSError:
            continue
    
    return games


if __name__ == "__main__":
    # Тестовый запуск
    steam = get_steam_path()
    if steam:
        print(f"Steam найден: {steam}")
        libraries = get_library_paths(steam)
        print(f"Библиотеки: {libraries}")
        games = get_all_installed_games(libraries)
        print(f"Найдено игр: {len(games)}")
        for app_id, name in list(games.items())[:5]:
            print(f"  [{app_id}] {name}")
    else:
        print("Steam не найден в системе")
