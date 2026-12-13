import sys
sys.path.insert(0, '.')
import logging

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')

from tests.run_pipeline_autonomous import validate_products_against_db

print('Testing validator...')
valid, dropped = validate_products_against_db(['500101', '999999', '500502'])
print(f'valid={valid}')
print(f'dropped={dropped}')
