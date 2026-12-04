import asyncio
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.db.session import get_engine
from app.db.base import Base
from app.modules.customers.models import Customer, CustomerAddress
from app.modules.users.models import User, UserRole
from sqlalchemy import select

async def init_tables():
    engine = get_engine()
    if not engine:
        print("No database engine configured.")
        return
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Check if customer 1 exists
        res = await conn.execute(select(Customer).where(Customer.id == 1))
        cust = res.first()
        if not cust:
            # Check or create a user for customer 1
            user_res = await conn.execute(select(User).where(User.id == 1))
            usr = user_res.first()
            if not usr:
                await conn.execute(
                    User.__table__.insert().values(
                        id=1,
                        email="customer@nexdrop.com",
                        hashed_password="hash",
                        full_name="Default Customer",
                        role=UserRole.CUSTOMER,
                        is_active=True,
                    )
                )
            await conn.execute(
                Customer.__table__.insert().values(
                    id=1,
                    user_id=1,
                    phone="+94770000001",
                    default_address="10 Main St, Colombo",
                    city="Colombo",
                    postal_code="00100",
                )
            )
            print("Seeded Customer 1 into database.")
    print("Database tables & initial customer verified successfully.")

if __name__ == "__main__":
    asyncio.run(init_tables())
