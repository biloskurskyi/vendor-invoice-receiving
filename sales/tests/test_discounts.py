import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection, transaction
from django.urls import reverse
from rest_framework.test import APIClient

from sales.models import Discount, Employee, Role, Sale, SaleLine, Store
from sales.services import approve_discount, reject_discount

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def sales_example(settings):
    settings.DEMO_USER_PASSWORD = 'test-only-password'
    settings.PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
    # The test with real transactions clears all tables after it, also the roles from the migration.
    for name, max_percent in {'associate': Decimal('5'), 'manager': Decimal('20'), 'owner': None}.items():
        Role.objects.get_or_create(name=name, defaults={'max_percent': max_percent})
    call_command('load_sales_example')


def user_named(username):
    return get_user_model().objects.get(username=username)


def api(username):
    client = APIClient()
    client.force_authenticate(user_named(username))
    return client


def apply(username, percent, sale_id=1001, line_id=None):
    data = {'percent': percent, 'line_id': line_id}
    return api(username).post(reverse('api_sale_discount', args=[sale_id]), data, format='json')


def decide(username, action, discount):
    return api(username).post(reverse(f'api_discount_{action}', args=[discount.pk]))


def complete(username, sale_id=1001):
    return api(username).post(reverse('api_sale_complete', args=[sale_id]))


def sale_with_lines(*lines):
    sale = Sale.objects.create(store=Store.objects.get(), created_by=user_named('maya'))
    for price, quantity in lines:
        SaleLine.objects.create(
            sale=sale, sku='RNG-1', description='Ring', unit_price=price, unit_cost=Decimal('0'), quantity=quantity
        )
    return sale


# Danger: the customer leaves with a price that nobody approved, or the price changes after the customer paid.
def test_sale_is_completed_only_after_the_decision_and_then_never_changes():
    apply('maya', '10')
    discount = Discount.objects.get()

    assert complete('maya').status_code == 400
    assert Sale.objects.get(pk=1001).status == Sale.Status.OPEN

    approved = decide('dev', 'approve', discount).json()
    assert (approved['discount'], approved['total']) == ('115.90', '1043.08')
    assert complete('maya').status_code == 200

    assert complete('maya').status_code == 400
    assert apply('elena', '50').status_code == 400
    assert decide('elena', 'cancel', discount).status_code == 400
    assert Discount.objects.get().status == Discount.Status.APPROVED


# Danger: an associate gives 5% again and again, and the discounts are added together.
def test_second_five_percent_is_not_added_to_the_first():
    assert apply('maya', '5').status_code == 201

    assert apply('maya', '5').status_code == 400

    sale = api('maya').get(reverse('api_sale_detail', args=[1001])).json()
    assert sale['discount'] == '57.95'


# Danger: a user asks for a big discount and approves it alone, so the limit means nothing.
def test_user_cannot_approve_their_own_request_above_their_limit():
    apply('maya', '10')

    assert decide('maya', 'approve', Discount.objects.get()).status_code == 403

    assert Discount.objects.get().status == Discount.Status.PENDING


# Danger: a manager goes above 20% with the help of an associate. Exactly 20% is allowed.
@pytest.mark.parametrize(
    ('percent', 'code', 'status'), [('20', 200, 'approved'), ('20.01', 403, 'pending'), ('30', 403, 'pending')]
)
def test_manager_approves_only_up_to_their_own_limit(percent, code, status):
    apply('maya', percent)

    assert decide('dev', 'approve', Discount.objects.get()).status_code == code

    assert Discount.objects.get().status == status


# Danger: 20% is a normal percent for a manager, but on a big sale it is 10,000.00 lost without the owner.
def test_discount_above_the_store_amount_waits_for_the_owner():
    waiting = apply('dev', '20', sale_id=1002).json()
    discount = Discount.objects.get()
    assert waiting['discounts'][0]['status'] == 'pending'
    assert waiting['discounts'][0]['needs_owner'] is True
    assert waiting['total'] == '50000.00'

    assert decide('rosa', 'approve', discount).status_code == 403
    assert decide('elena', 'approve', discount).json()['total'] == '40000.00'


# Danger: two requests of 600.00 are each below the store limit of 1,000.00, but together they are 1,200.00.
def test_item_discounts_are_counted_together_when_a_manager_approves():
    sale = sale_with_lines((Decimal('6000.00'), 1), (Decimal('6000.00'), 1))
    for line in sale.lines.all():
        apply('maya', '10', sale_id=sale.pk, line_id=line.pk)
    first, second = Discount.objects.all()

    assert decide('dev', 'approve', first).status_code == 200
    assert decide('dev', 'approve', second).status_code == 403

    second.refresh_from_db()
    assert second.status == Discount.Status.PENDING


# Danger: a small percent on many pieces passes without the owner. Exactly 10 pieces are allowed.
@pytest.mark.parametrize(('quantity', 'status'), [(10, 'approved'), (12, 'pending')])
def test_discount_on_too_many_pieces_waits(quantity, status):
    sale = sale_with_lines((Decimal('10.00'), quantity))

    apply('maya', '5', sale_id=sale.pk)

    assert Discount.objects.get().status == status


# Danger: a manager raises the store limit first and then approves the huge discount alone.
def test_manager_cannot_change_the_store_limits():
    response = api('dev').patch(reverse('api_store'), {'max_discount_amount': '99999.00'}, format='json')

    assert response.status_code == 403
    assert Store.objects.get().max_discount_amount == Decimal('1000.00')


# Danger: a wrong sum or a wrong rounding, and the customer pays a wrong price on every sale.
@pytest.mark.parametrize(
    ('percents', 'discount', 'total'),
    [({None: '5'}, '57.95', '1101.03'), ({'RNG-1001': '10', 'CHN-2003': '5'}, '102.90', '1056.08')],
)
def test_customer_pays_the_exact_price(percents, discount, total):
    lines = {line.sku: line.pk for line in SaleLine.objects.filter(sale=1001)}

    for sku, percent in percents.items():
        response = apply('dev', percent, line_id=lines.get(sku))

    sale = response.json()
    assert (sale['subtotal'], sale['discount'], sale['total']) == ('1158.98', discount, total)


# Danger: a user of another store sees the sale or gives away the money of this store. Even an owner must not.
def test_user_of_another_store_cannot_see_or_change_the_sale():
    stranger = get_user_model().objects.create_user(username='stranger')
    Employee.objects.create(
        user=stranger, role=Role.objects.get(name='owner'), store=Store.objects.create(name='Another store')
    )
    apply('maya', '10')
    discount = Discount.objects.get()

    responses = [
        api('stranger').get(reverse('api_sale_detail', args=[1001])),
        apply('stranger', '50'),
        complete('stranger'),
        *[decide('stranger', action, discount) for action in ('approve', 'reject', 'cancel')],
    ]

    assert [response.status_code for response in responses] == [404] * 6
    assert Discount.objects.get().status == Discount.Status.PENDING


# Danger: a discount for the whole sale and a discount for one item are added together.
@pytest.mark.parametrize('whole_sale_first', [True, False])
def test_whole_sale_and_item_discounts_are_never_mixed(whole_sale_first):
    line_id = SaleLine.objects.get(sku='RNG-1001').pk
    first, second = (None, line_id) if whole_sale_first else (line_id, None)
    assert apply('maya', '5', line_id=first).status_code == 201

    assert apply('maya', '5', line_id=second).status_code == 400

    assert Discount.objects.get().line_id == first


# Danger: a strange percent raises the price, makes it negative or breaks the server.
@pytest.mark.parametrize('percent', ['0', '-5', '100.01', 'NaN'])
def test_strange_percent_is_refused(percent):
    assert apply('elena', percent).status_code == 400

    assert not Discount.objects.exists()


# Danger: the discount is saved in one sale but points to an item of another sale.
def test_line_from_another_sale_is_refused():
    line_id = SaleLine.objects.get(sale=1002).pk

    assert apply('elena', '5', sale_id=1001, line_id=line_id).status_code == 400

    assert not Discount.objects.exists()


def wait_for_blocked_requests(count):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        with connection.cursor() as cursor:
            cursor.execute('SELECT count(DISTINCT pid) FROM pg_locks WHERE NOT granted')
            if cursor.fetchone()[0] == count:
                return
        time.sleep(0.05)
    pytest.fail(f'{count} requests did not wait for the lock of the sale.')


# Danger: Dev approves and Rosa rejects at the same moment, and both see "done". The test holds the sale until both wait.
@pytest.mark.django_db(transaction=True)
def test_only_one_of_two_decisions_at_the_same_time_is_saved():
    apply('maya', '10')
    discount_id = Discount.objects.get().pk

    def run(decision, username):
        try:
            decision(Discount.objects.get(pk=discount_id), user_named(username))
            return username
        except ValidationError:
            return None
        finally:
            connection.close()

    with ThreadPoolExecutor() as pool:
        with transaction.atomic():
            Sale.objects.select_for_update().get(pk=1001)
            decisions = [pool.submit(run, approve_discount, 'dev'), pool.submit(run, reject_discount, 'rosa')]
            wait_for_blocked_requests(2)
        saved = [decision.result() for decision in decisions]

    winners = [username for username in saved if username]
    assert len(winners) == 1
    discount = Discount.objects.get()
    assert discount.decided_by.username == winners[0]
    assert discount.status == {'dev': 'approved', 'rosa': 'rejected'}[winners[0]]
