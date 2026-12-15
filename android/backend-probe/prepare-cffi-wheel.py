"""Use Android's untagged extension suffix instead of the Linux host suffix."""
import runpy
import os
import sys
import sysconfig

sysconfig.get_config_vars()['EXT_SUFFIX'] = '.so'
sys.path.insert(0, os.getcwd())
runpy.run_path('setup.py', run_name='__main__')
