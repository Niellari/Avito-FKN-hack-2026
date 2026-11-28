from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from engine.harness import load_config,load_profile_tools

def profile_module(task):
    profile=ROOT/'profiles'/f'task_{task}'
    cls=load_profile_tools(profile,load_config(profile))
    return sys.modules[cls.__module__]
