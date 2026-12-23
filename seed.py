import os
from app.auth import create_user
from app.db import init_db, pool

init_db()
create_user("admin@example.com", os.environ["ADMIN_PASSWORD"], "admin")
pool.close()
