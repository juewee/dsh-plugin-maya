"""Test sequence diagnostics without a Maya installation."""
import json
import os
import runpy
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch


class SequenceTest(unittest.TestCase):
    def setUp(self):
        maya = MagicMock()
        self.cmds = maya.cmds
        self.cmds.ls.return_value = ['image']
        self.cmds.nodeType.return_value = 'file'
        self.cmds.listConnections.return_value = []
        self.values = [1, 2, 3, 1, 2]
        self.offset = 0
        self.path = 'relative.0001.png'

        def attr(plug, time=101, **kwargs):
            return {'useFrameExtension': True, 'frameOffset': self.offset,
                    'frameExtension': self.values[time-101],
                    'fileTextureName': self.path}[plug.split('.')[-1]]
        self.cmds.getAttr.side_effect = attr
        with patch.dict(sys.modules, {'maya': maya, 'maya.cmds': self.cmds}):
            self.audit = runpy.run_path('lib/scene_tools.py')['sequence_audit']

    def run_case(self, **args):
        return self.audit(dict(start=101, end=100+len(self.values), **args))

    def test_cycle_and_offsets(self):
        self.offset = 9
        row = self.run_case(cycle=[10, 12])['rows'][0]
        self.assertEqual((row['status'], row['wraps'], row['first'], row['last']),
                         ('ok', 1, 10, 11))
        self.assertEqual(self.run_case()['rows'][0]['examples'], [[104, 12, 10]])
        self.assertEqual(self.run_case(cycle=[10, 11])['rows'][0]['outside'], 1)
        self.cmds.currentTime.assert_not_called()
        self.cmds.setAttr.assert_not_called()

    def test_bounded_report(self):
        self.values = [1, 1, 3, 5, 4, 4]
        with tempfile.TemporaryDirectory() as tmp, patch('tempfile.mkdtemp', return_value=tmp):
            result = self.run_case(save=True)
            self.assertEqual(result['status'], 'review')
            row = result['rows'][0]
            self.assertEqual((row['holds'], row['jumps']), (2, 3))
            self.assertEqual(row['examples'], [[102, 1, 1], [103, 1, 3], [104, 3, 5]])
            self.assertNotIn('details', result)
            with open(result['reportPath']) as f:
                details = json.load(f)['details']['image']
            self.assertEqual(details['values'], self.values)
            self.assertEqual(len(details['issues']), 5)

    def test_files(self):
        self.assertEqual(self.run_case(checkFiles=True)['rows'][0]['files']['status'], 'unsupportedPath')
        with tempfile.TemporaryDirectory() as tmp:
            self.path = os.path.join(tmp, 'petals_0000001.png')
            for i in [1, 3]:
                with open(os.path.join(tmp, 'petals_%07d.png' % i), 'wb') as f:
                    f.write(b'only checking names')
            row = self.run_case(nodes=['image'], cycle=[1, 3], checkFiles=True)['rows'][0]
            self.assertEqual(row['status'], 'review')
            self.assertEqual(row['files'], dict(status='missing', missingCount=1, examples=[2]))
            self.cmds.listConnections.return_value = ['expr']
            self.assertEqual(self.run_case(checkFiles=True)['rows'][0]['files']['status'], 'drivenPath')
        self.cmds.listConnections.return_value = []
        self.assertEqual(self.run_case(checkFiles=True)['rows'][0]['files']['status'], 'unavailable')

    def test_scope(self):
        self.cmds.ls.return_value = []
        self.assertEqual(self.run_case()['status'], 'empty')
        self.cmds.ls.return_value = ['n%d' % i for i in range(9)]
        with self.assertRaises(ValueError):
            self.run_case()
        for args in [dict(start=1, end=0), dict(start=1, end=10001),
                     dict(start=1, end=3, cycle=[2, 1])]:
            with self.assertRaises(ValueError):
                self.audit(args)
        self.cmds.getAttr.side_effect = None
        self.cmds.getAttr.return_value = False
        self.assertEqual(self.run_case(nodes=['image'])['rows'][0]['status'], 'disabled')
        self.cmds.objExists.return_value = False
        with self.assertRaises(ValueError):
            self.run_case(nodes=['unknown'])


if __name__ == '__main__':
    unittest.main()
