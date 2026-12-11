import unittest
from view_trace import cell,display_arm
class Display(unittest.TestCase):
 def test_scheduler_display_names(self):
  self.assertEqual(display_arm("Ctick"),"scx_cohort")
  self.assertEqual(display_arm("ctick"),"scx_cohort")
  self.assertEqual(display_arm("E"),"EEVDF")
 def test_mixed_is_not_sampled_worker(self):
  self.assertEqual(cell([{'start_ns':0,'end_ns':5,'tid':1},{'start_ns':5,'end_ns':10,'tid':2}],0,10,{1},{2}),':')
 def test_exact_roles(self):
  self.assertEqual(cell([{'start_ns':0,'end_ns':10,'tid':1}],0,10,{1},{2}),'W')
  self.assertEqual(cell([{'start_ns':0,'end_ns':10,'tid':2}],0,10,{1},{2}),'C')
 def test_unknown_display_does_not_imply_worker(self):
  self.assertEqual(cell([{'start_ns':0,'end_ns':10,'tid':3}],0,10,{1},{2}),'.')
if __name__=='__main__':unittest.main()
