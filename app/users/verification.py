from django.conf import settings
from django.core import signing

SALT = settings.SALT
MAX_AGE = 20 * 60


# makes a session token and adds a salt
def make_token(user) -> str:
    return signing.dumps({"uid": user.pk}, salt=SALT)


# read token
def read_token(token: str) -> int | None:
    try:
        return signing.loads(token, salt=SALT, max_age=MAX_AGE)["uid"]
    except signing.BadSignature:
        return None
