"""Gem sale windows must stay inside the client's signed 32-bit range.

Script_1925 filters sale records with signed comparisons, so an EndEpoch above
2**31-1 turns negative on the client and silently hides every record.  That
leaves the gem purchase index at -1, which is what produced the crash and the
missing gem-screen sprites.
"""
import unittest

from villagelife.protocol.original_client.services import (
    GEM_SALE_END_EPOCH, OriginalClientGame,
)


class _Definitions:
    def __init__(self, items=None):
        self.items = items or [
            {'GemPurchaseSet': '1', 'PanelOrder': '1'},
            {'GemPurchaseSet': '1', 'PanelOrder': '2'},
        ]

    def matching(self, table, field, value):
        if table == 'GemPurchaseSet':
            return [{'id': '1' if str(value) == '2' else '2', 'PayerType': str(value)}]
        if table == 'GemPurchaseSetItem':
            return [dict(item, GemPurchaseSet=value) for item in self.items]
        raise AssertionError((table, field, value))


def _read(payments, items=None):
    game = object.__new__(OriginalClientGame)
    game.defs = _Definitions(items)
    result = game._normal_read(
        {'normal': {'payments': payments}}, 'ClientData/GetGemSaleData', {}, None)
    return result['result']['GemSaleBehaviours']


class GemSaleWindowTests(unittest.TestCase):
    def test_non_payer_gets_the_sale_set(self):
        records = _read([])
        self.assertTrue(records)
        self.assertTrue(all(r['GemPurchaseSetId'] == '1' for r in records))

    def test_payer_gets_the_regular_set(self):
        records = _read([{'id': 'payment'}])
        self.assertTrue(records)
        self.assertTrue(all(r['GemPurchaseSetId'] == '2' for r in records))

    def test_end_epoch_is_positive_when_read_as_signed_int32(self):
        for record in _read([]):
            end = int(record['EndEpoch'])
            self.assertGreater(end, 0)
            self.assertLess(end, 2**31)

    def test_oversized_end_epoch_is_clamped(self):
        records = _read([], items=[{
            'GemPurchaseSet': '2', 'PanelOrder': '3',
            'StartEpoch': '-5', 'EndEpoch': '4102444800',
        }])
        self.assertEqual(records[0]['Priority'], '3')
        self.assertEqual(records[0]['StartEpoch'], '0')
        self.assertEqual(records[0]['EndEpoch'], str(GEM_SALE_END_EPOCH))
        self.assertLess(int(records[0]['EndEpoch']), 2**31)


if __name__ == '__main__':
    unittest.main()
