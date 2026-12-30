from bot.config import validate, LOG_LEVEL
from bot.db import init_db
import logging

if __name__ == "__main__":
    logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    validate("admin")
    init_db()
    from bot.admin import run
    run()
