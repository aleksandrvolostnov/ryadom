
import sys
from pathlib import Path

# Корневая папка проекта Ryadom
ROOT_DIR = Path(__file__).resolve().parent.parent

# Добавляем корень проекта в путь импорта Python
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

# Импортируем Flask-приложение из основного файла
from app import app
