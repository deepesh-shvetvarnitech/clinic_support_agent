
Write-Host "`n========== 1. GIT REPOSITORY ==========" -ForegroundColor Cyan
git rev-parse --is-inside-work-tree
git remote -v

Write-Host "`n========== 2. PYTHON VIRTUAL ENVIRONMENT ==========" -ForegroundColor Cyan
python --version
python -c "import sys; print('Virtual Environment:', sys.prefix != sys.base_prefix); print('Python Path:', sys.executable)"

Write-Host "`n========== 3. DEPENDENCIES ==========" -ForegroundColor Cyan
pip check
pip list

Write-Host "`n========== 4. FASTAPI CONFIGURATION ==========" -ForegroundColor Cyan
python -c "from app.main import app; print('FastAPI:', app.title); print('Routes:', [r.path for r in app.routes])"

Write-Host "`n========== 5. ENVIRONMENT VARIABLES ==========" -ForegroundColor Cyan
Test-Path .\.env
Test-Path .\.env.example
Select-String -Path .\.gitignore -Pattern "^\.env"

Write-Host "`n========== 6. ASYNC POSTGRESQL ==========" -ForegroundColor Cyan
python -c "from app.db.session import engine, AsyncSessionLocal, check_database_connection; print('Async Engine:', engine is not None); print('Async Session:', AsyncSessionLocal is not None)"

@'
import asyncio
from app.db.session import check_database_connection, close_database_connection

async def main():
    try:
        print("PostgreSQL connected:", await check_database_connection())
    except Exception as error:
        print("PostgreSQL failed:", type(error).__name__, str(error))
    finally:
        await close_database_connection()

asyncio.run(main())
'@ | python

Write-Host "`n========== 7. REDIS CONNECTION ==========" -ForegroundColor Cyan
docker exec clinic_support_redis redis-cli ping

@'
import asyncio
from app.core.redis import check_redis_connection, close_redis_connection

async def main():
    try:
        print("Redis connected:", await check_redis_connection())
    except Exception as error:
        print("Redis failed:", type(error).__name__, str(error))
    finally:
        await close_redis_connection()

asyncio.run(main())
'@ | python

Write-Host "`n========== 8. CENTRALIZED SETTINGS ==========" -ForegroundColor Cyan
python -c "from app.core.config import settings; print('Settings loaded:', settings is not None); print('Debug:', settings.debug); print('Redis URL configured:', bool(settings.redis_url)); print('Database URL configured:', bool(settings.database_url))"

Write-Host "`n========== 9. STRUCTURED LOGGING ==========" -ForegroundColor Cyan
python -c "from app.core.logging import setup_logging, get_logger; setup_logging(); logger=get_logger('verification'); logger.info('Logging verification successful'); logger.warning('Warning test'); logger.error('Error test')"

Write-Host "`n========== 10. HEALTH CHECK ENDPOINTS ==========" -ForegroundColor Cyan
python -c "from app.main import app; print('Root endpoint:', any(r.path == '/' for r in app.routes)); print('Health endpoint:', any(r.path == '/health' for r in app.routes))"

Write-Host "`n========== 11. DOCKER COMPOSE ==========" -ForegroundColor Cyan
docker compose config
docker compose ps
docker exec clinic_support_redis redis-cli ping

Write-Host "`n========== 12. RUFF CODE QUALITY ==========" -ForegroundColor Cyan
ruff --version
ruff check .
ruff format --check .





Bilkul. Abhi hum aapke Clinic Support Agent project mein Docker, PostgreSQL, Redis aur Alembic start/check karenge. Celery ko bhi check karenge ki uska worker configured hai ya nahi.

Aap already correct project folder aur virtual environment mein ho:
(venv) PS D:\Company_projects\Internal_project\clinic_support_agent>


Step 1 — Docker aur PostgreSQL start karo
PowerShell mein ye commands ek-ek karke run karo:
docker info


Agar Docker Desktop running nahi hai, toh Docker Desktop open karo aur phir:
Start-Service postgresql-x64-17


PostgreSQL check:
Get-Service postgresql-x64-17


Step 2 — Redis container start karo
docker compose up -d redis


Redis check:
docker ps
docker exec clinic_support_redis redis-cli ping


Expected
PONG


Step 3 — Alembic migrations
Alembic koi continuously running server nahi hai. Ye database migrations apply karta hai.

Pehle current migration check karo:
alembic current


Phir latest migration apply/check karo:
alembic upgrade head


Dobara verify:
alembic current


Aapke project ki previously applied migration 2f5c4d96ac67 thi.