import pandas as pd
from sqlalchemy import create_engine, text, String

# ====================================================================
# A. CONFIGURATION
# ====================================================================

# Database connection settings
MYSQL_USER = 'root'
MYSQL_PASSWORD = ''
MYSQL_HOST = 'localhost'
MYSQL_DB = 'USA_adult_db' 

# Create SQLAlchemy engine for MySQL connection
DATABASE_URL = f"mysql+pymysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}/{MYSQL_DB}"
engine = create_engine(DATABASE_URL)

# Column categorization lists (for normalization)
MAIN_COLS = ['Age', 'fnlwgt', 'CapitalGain', 'CapitalLoss', 'HoursPerWeek']
UNIQUE_COLS = ['WorkClass', 'Education', 'EducationNum', 'MaritalStatus', 'Occupation', 'Relationship', 'Race', 'Sex', 'Income', 'NativeCountry']
CSV_FILE_PATH = 'data/adult.csv' 

# Define all columns in their correct CSV order
ALL_COLS = [
    'Age', 'WorkClass', 'fnlwgt', 'Education', 'EducationNum', 'MaritalStatus', 
    'Occupation', 'Relationship', 'Race', 'Sex', 'CapitalGain', 'CapitalLoss', 
    'HoursPerWeek', 'NativeCountry', 'Income'
]

# ====================================================================
# B. EXTRACTION AND DATA PREPARATION
# ====================================================================

# Load dataset
try:
    df = pd.read_csv(
        CSV_FILE_PATH,
        sep=',',
        names=ALL_COLS,
        header=None,
        skipinitialspace=True
    )
except FileNotFoundError:
    print(f"Error: File not found at path {CSV_FILE_PATH}")
    exit()

# Replace '?' with NA and impute missing values for all relevant columns
df = df.replace('?', pd.NA)
df[UNIQUE_COLS] = df[UNIQUE_COLS].fillna('Unknown')
for col in MAIN_COLS:
    if df[col].dtype == 'object':
        df[col] = df[col].fillna('Unknown')

print("1. Data loaded and pre-processed.")

# Prepare main DataFrame copy for the merge operations
main_df = df[MAIN_COLS + UNIQUE_COLS].copy()

# ====================================================================
# C. CREATING LOOKUP TABLES AND MAPPING FOREIGN KEYS
# ====================================================================

with engine.connect() as connection:
    for col in UNIQUE_COLS:
        table_name = f'unique_{col.lower()}'
        
        # 1. Create a DataFrame of unique values (the lookup table content)
        unique_df = pd.DataFrame({
            f'{col}_Name': df[col].unique() 
        })
        
        # 2. Save lookup table to the database
        unique_df.to_sql(table_name, con=engine, if_exists='replace', index=False)
        
        # 3. Add Primary Key (id) to the new table using raw SQL
        connection.execute(text(f"""
        ALTER TABLE {table_name}
        ADD COLUMN id INT PRIMARY KEY AUTO_INCREMENT FIRST;
        """))
        
        # 4. Read the mapping (Name -> ID) back from the database
        map_df = pd.read_sql(table_name, connection)
        
        # 5. Merge the mapping into the main DataFrame (replacing text with ID)
        main_df = main_df.merge(
            map_df,
            left_on=col,
            right_on=f'{col}_Name',
            how='left'
        )
        
        # 6. Assign the new ID as the Foreign Key (FK)
        main_df[f'{col}_ID'] = main_df['id']
        
        # 7. Drop the original text column and temporary merge columns
        main_df = main_df.drop(columns=[col, f'{col}_Name', 'id'])
        
        print(f"   -> Created lookup table '{table_name}' and generated FK '{col}_ID'.")

# ====================================================================
# D. SAVING MAIN TABLE AND ADDING CONSTRAINTS
# ====================================================================

# Final column set for the normalized main table
final_main_cols = [col for col in main_df.columns if not col.endswith('_Name')]
MAIN_TABLE_NAME = 'osoby_glowne'

# Save the final normalized main table to the database
main_df[final_main_cols].to_sql(
    MAIN_TABLE_NAME,
    con=engine,
    if_exists='replace',
    index=False,
    dtype={'NativeCountry': String(50)}
)

# Prepare SQL statements to add Primary Key and Foreign Key constraints
statements = []
statements.append(f"ALTER TABLE {MAIN_TABLE_NAME} ADD COLUMN id INT PRIMARY KEY AUTO_INCREMENT FIRST;")

for col in UNIQUE_COLS:
    fk_name = f'{col}_ID'
    unique_table_name = f'unique_{col.lower()}'
    
    # Ensure FK column type is INT before adding constraint
    statements.append(f"ALTER TABLE {MAIN_TABLE_NAME} MODIFY COLUMN {fk_name} INT;")
    # Add Foreign Key constraint linking to the lookup table
    statements.append(f"ALTER TABLE {MAIN_TABLE_NAME} ADD CONSTRAINT fk_{col} FOREIGN KEY ({fk_name}) REFERENCES {unique_table_name}(id);")

try:
    with engine.connect() as connection:
        for stmt in statements:
            connection.execute(text(stmt))
        connection.commit()
    print("2. Main table saved.")
    print(f"\nNormalization process COMPLETED. Created main table '{MAIN_TABLE_NAME}' and {len(UNIQUE_COLS)} lookup tables.")

except Exception as e:
    print(f"Error finalizing keys/indexes: {e}")