import ast
import sys
try:
    ast.parse(open('scripts/init_knowledge_base.py','r',encoding='utf-8').read())
    print('OK - 语法正确')
except SyntaxError as e:
    print(f'语法错误: {e}')
    sys.exit(1)
