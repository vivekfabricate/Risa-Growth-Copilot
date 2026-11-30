import os
import tempfile

_tmp = tempfile.mkdtemp(prefix='gc_test_')
os.environ['GROWTH_DB'] = os.path.join(_tmp, 'test.db')
os.environ['GROWTH_QUIET'] = '1'
for k in ('LLM_API_KEY', 'GEMINI_API_KEY', 'OPENAI_API_KEY', 'LLM_BASE_URL', 'LLM_MODEL'):
    os.environ.pop(k, None)

from growth import db  # noqa: E402

db.DB_PATH = os.environ['GROWTH_DB']


def fresh():
    """A connection to a freshly seeded database (original data + default plan)."""
    for suffix in ('', '-wal', '-shm'):
        try:
            os.remove(db.DB_PATH + suffix)
        except FileNotFoundError:
            pass
    return db.init(db.DB_PATH)
