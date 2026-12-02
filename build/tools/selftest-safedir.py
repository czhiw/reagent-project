import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) if '__file__' in dir() else '.')
from _safedir import test_dir

print('正向 install:', test_dir('D:\\ReagentTest66', kind='install'))
print('正向 data   :', test_dir('D:\\ReagentTestData66', kind='data'))
bads = [os.path.splitdrive(os.getcwd())[0] + '\\',
        'D:\\ReagentData66',
        'D:\\ReagentData',
        os.path.join(os.environ['LOCALAPPDATA'], 'Reagent', 'data')]
for bad in bads:
    try:
        test_dir(bad, kind='data')
        print('BAD 通过了:', bad)
    except SystemExit:
        print('拦截 ok:', bad)
