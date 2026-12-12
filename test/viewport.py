"""Check viewport cleanup without requiring a display or a Maya license."""
import runpy
import sys
import unittest
from unittest.mock import MagicMock, patch


class ViewportTest(unittest.TestCase):
    def test_restore(self):
        maya = MagicMock()
        cmds = maya.cmds
        cmds.about.return_value = False
        cmds.getPanel.return_value = ['modelPanel4']
        cmds.modelPanel.return_value = 'persp'
        cmds.currentTime.return_value = 20
        cmds.getAttr.return_value = 16 / 9
        with patch.dict(sys.modules, {'maya': maya, 'maya.cmds': cmds}):
            capture = runpy.run_path('lib/scene_tools.py')['capture']

        args = dict(camera='shot', panel='modelPanel4', start=101, end=103)
        with patch('tempfile.mkdtemp', return_value='preview'), patch('os.listdir', return_value=[
            'frame0101.png', 'frame0102.png', 'frame0103.png',
        ]):
            cmds.playblast.return_value = 'preview/frame'
            self.assertEqual(capture(args, False)['frames'], 3)
            cmds.playblast.side_effect = RuntimeError('panel unavailable')
            with self.assertRaisesRegex(RuntimeError, 'panel unavailable'):
                capture(args, True)
            cmds.modelPanel.assert_called_with('modelPanel4', e=True, camera='persp')
            cmds.currentTime.assert_called_with(20)


if __name__ == '__main__':
    unittest.main()
