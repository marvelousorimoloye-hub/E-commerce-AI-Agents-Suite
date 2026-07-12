#generate_mock_data.py
import pandas as pd
import numpy as np

np.random.seed(42)
dates = pd.date_range(start='2023-01-01', end='2025-12-31', freq='D')
products = ['Product_A', 'Product_B', 'Product_C']

data = []
for prod in products:
    base_sales = np.random.randint(80, 180)
    sales = base_sales + np.random.normal(0, 25, len(dates)) + 15 * np.sin(np.arange(len(dates)) / 30)
    sales = np.maximum(sales, 10).astype(int)
    
    for i, date in enumerate(dates):
        # Higher starting inventory + some variation
        inventory = np.random.randint(300, 1200) if i == 0 else None
        data.append({
            'date': date.date(),
            'product': prod,
            'sales': int(sales[i]),
            'inventory': inventory or np.random.randint(100, 800),
            'lead_time_days': np.random.choice([7, 14, 21])  # Supplier lead time
        })

df = pd.DataFrame(data)
df.to_csv('data/mock_sales_inventory.csv', index=False)
print("✅ Improved mock data generated!")
print(df.groupby('product').agg({'sales':'mean', 'inventory':'mean', 'lead_time_days':'first'}))