"""Tests for season date helpers."""

from datetime import date

from services.dates import build_delivery_dates, pick_default_date, ru_date

SEASON = ['2027-02-13', '2027-02-14', '2027-03-07', '2027-03-08']


def test_ru_date_formats():
    assert ru_date('2027-02-14') == '14 февраля'
    assert ru_date('2027-03-08 10:00:00', short=True) == '8 мар'
    assert ru_date(None) == ''


def test_default_date_follows_calendar():
    assert pick_default_date(SEASON, date(2027, 1, 20)) == '2027-02-13'
    assert pick_default_date(SEASON, date(2027, 2, 20)) == '2027-03-07'
    assert pick_default_date(SEASON, date(2027, 6, 1)) == '2027-03-08'


def test_labels_are_short_month_names():
    assert [d['label'] for d in build_delivery_dates(SEASON)] == ['13 фев', '14 фев', '7 мар', '8 мар']
