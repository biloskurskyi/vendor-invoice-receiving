import pytest
from django.db import connection


# Row locks used for receiving exist only in a real server database; SQLite would pass tests and lose them.
@pytest.mark.django_db
def test_database_is_postgres_and_answers():
    assert connection.vendor == 'postgresql'
    with connection.cursor() as cursor:
        cursor.execute('SELECT 1')
        assert cursor.fetchone() == (1,)
