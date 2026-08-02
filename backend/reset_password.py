from app.db.session import SessionLocal
from app.auth.hashing import hash_password
from app.models.user import User

EMAIL = "member@test.com"
NEW_PASSWORD = "password123"

db = SessionLocal()
user = db.query(User).filter(User.email == EMAIL).one()
user.password_hash = hash_password(NEW_PASSWORD)
db.commit()
print(f"Password reset for {user.email}")
