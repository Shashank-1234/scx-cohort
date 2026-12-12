"""Source pins for the validated demo; no private experiment manifest required."""
import hashlib
from pathlib import Path

SOURCE_SHA256 = {'src/env/exp.sh': 'f41558bfe96ff5b15ca8503bbb598995108c6463ff7d35cf40404a465ecaba8c',
 'src/env/final_synthetic.py': '8419279143ed86df6517784832b6ab47c03db2abc3c6c5fc6a79b1d2169d88b0',
 'src/env/guest/cohort-trace.sh': 'db22e1b3c8cd576fcbe86b79587138ddf0c9931fe2f79006c2f42d573e955803',
 'src/env/guest/trace_check.py': 'a0da1607dba6c5b6330ee2376a5c1e92306612922d54d3b3014f730d658ad9d4',
 'src/env/p10.sh': '5ff070e0c424dbc663b4e4e7383162c244c130f2881d0901fc55a677cfa8e8ce',
 'src/harness/analyze_p05.py': 'a3b9d9913b7feb72cac3caf7e9b7a134e10beef37fe43eba4c8f5c050e06f6fe',
 'src/harness/analyze_p10.py': 'd5000319fc82af95b319af763b3069c0184c9e41f906cc6ded5ab0ca1c9b8a89',
 'src/harness/analyze_p10_skew.py': '2237e5ce30ea116a0ce2d7a16503beca02495a5b2bb1f0c7d146bf2e7134c7c8',
 'src/harness/cg_service.py': '9de6dc091fac0af09bd6f42bd8de91f249849a76b71d9b120600c73f09b65310',
 'src/harness/final_support.py': '37ff3fa4c754aa0d742d78e83d81ef7b0f79dbf0e9f8dd83618a3accd4216c53',
 'src/harness/lib.py': 'a1a11ab92f5772def7c8229a3c6354936ea234b51a4fe84807436e196c83ad82',
 'src/harness/p05.py': '6fedb56e4685bd9dbb814ac4a9c3816732f0e47b70d76fbd2df02c9ae4722d6b',
 'src/harness/p10.py': '90cf5fd7b0307f0ee08c8baa30cac8cc7fee37e96a55e986a9fb691fa30a5f74',
 'src/harness/plot_p10_progress.py': '415ed6236ec0a9e22c559a65c10854da859645fc1f8aebcd9380d8e11b0a0d34',
 'src/harness/runner.sh': '3913b85319b1e389fb0994f769619a63de1f13e9901fec3c017083de0fb422aa',
 'src/harness/summarize.py': 'c3d437f4a9ed63e09a7715d84b1505638a4a1184f8cd51daed3fd7e704733ed7',
 'src/harness/workloads/npb-cg.sh': '6e18bb0b8a07c01d0db8fac8ec0ea82408290d08fd5fa86ee4131da5f15d2288',
 'src/scheduler/scx_cohort/scx_cohort.bpf.c': '477ad1b0be6765994ce337542e756e5d8f75786852cff5b3d58ab190aa025bbd',
 'src/scheduler/scx_cohort/scx_cohort.c': 'a96ee60ee66ddec43e317444805af0b3b0a34ee2b8ad6810bae3cbe32550f929'}

def verify(root):
    for name,expected in SOURCE_SHA256.items():
        actual=hashlib.sha256((Path(root)/name).read_bytes()).hexdigest()
        if actual!=expected:
            raise ValueError('validated source changed: '+name)
    return len(SOURCE_SHA256)

if __name__=='__main__':
    print('Source pins PASS:',verify(Path(__file__).resolve().parents[2]))
