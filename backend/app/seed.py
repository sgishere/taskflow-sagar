import asyncpg
import bcrypt

SEED_USER_ID  = "00000000-0000-0000-0000-000000000001"
SEED_PROJ_ID  = "00000000-0000-0000-0000-000000000101"
SEED_TASK1_ID = "00000000-0000-0000-0000-000000000201"
SEED_TASK2_ID = "00000000-0000-0000-0000-000000000202"
SEED_TASK3_ID = "00000000-0000-0000-0000-000000000203"

TEST_EMAIL    = "test@example.com"
TEST_PASSWORD = "password123"


async def run(pool: asyncpg.Pool) -> None:
    hashed = bcrypt.hashpw(TEST_PASSWORD.encode(), bcrypt.gensalt(rounds=12)).decode()

    async with pool.acquire() as conn:
        async with conn.transaction():
            # Upsert test user
            await conn.execute(
                """
                INSERT INTO users(id, name, email, password_hash)
                VALUES($1, 'Test User', $2, $3)
                ON CONFLICT (email) DO UPDATE
                    SET name = excluded.name,
                        password_hash = excluded.password_hash
                """,
                SEED_USER_ID, TEST_EMAIL, hashed,
            )

            # Upsert seed project
            await conn.execute(
                """
                INSERT INTO projects(id, name, description, owner_id)
                VALUES($1, 'Seed Project', 'Project created by seed script', $2)
                ON CONFLICT (id) DO UPDATE
                    SET name = excluded.name,
                        description = excluded.description,
                        owner_id = excluded.owner_id
                """,
                SEED_PROJ_ID, SEED_USER_ID,
            )

            # Upsert 3 tasks
            tasks = [
                (SEED_TASK1_ID, "First task",  "A todo task",           "todo",        "low"),
                (SEED_TASK2_ID, "Second task", "An in-progress task",   "in_progress", "high"),
                (SEED_TASK3_ID, "Third task",  "A completed task",      "done",        "medium"),
            ]
            for task_id, title, desc, status, priority in tasks:
                await conn.execute(
                    """
                    INSERT INTO tasks(id, title, description, status, priority, project_id, creator_id)
                    VALUES($1, $2, $3, $4::task_status, $5::task_priority, $6, $7)
                    ON CONFLICT (id) DO UPDATE
                        SET title = excluded.title,
                            description = excluded.description,
                            status = excluded.status,
                            priority = excluded.priority,
                            updated_at = NOW()
                    """,
                    task_id, title, desc, status, priority, SEED_PROJ_ID, SEED_USER_ID,
                )
