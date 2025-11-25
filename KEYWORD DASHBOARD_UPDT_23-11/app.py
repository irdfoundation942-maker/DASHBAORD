import os
import pandas as pd
from flask import Flask, render_template, request, jsonify
from io import StringIO

app = Flask(__name__, template_folder='.', static_folder='.')

# CSV Files
DB_CSV = "keywords_database.csv"
LEGACY_CSV = "COMBINED KW.csv"
PUBLISHED_CSV = "published_keyword.csv"

# In-memory cache for ultra-fast operations
db_cache = None
last_modified = 0

def load_db_cache():
    """Load CSV into memory cache for ultra-fast operations"""
    global db_cache, last_modified

    if os.path.exists(DB_CSV):
        current_modified = os.path.getmtime(DB_CSV)
        if db_cache is None or current_modified != last_modified:
            # Optimize: specify dtypes to reduce memory and increase speed
            try:
                db_cache = pd.read_csv(DB_CSV, dtype={
                    'keyword': str,
                    'volume': str,
                    'type': str,
                    'status': str
                }, encoding='utf-8')
                # CRITICAL: Replace NaN with empty string to prevent JSON errors
                db_cache = db_cache.fillna('')
            except Exception as e:
                print(f"Error loading DB cache: {e}")
                db_cache = pd.DataFrame(columns=['keyword', 'volume', 'type', 'status'])
            
            last_modified = current_modified
            print(f"Loaded {len(db_cache)} keywords into cache")
    else:
        db_cache = pd.DataFrame(columns=['keyword', 'volume', 'type', 'status'])
        save_db_cache()

    return db_cache

def save_db_cache():
    """Save cache back to CSV - optimized for speed"""
    global db_cache, last_modified
    if db_cache is not None:
        db_cache.to_csv(DB_CSV, index=False, encoding='utf-8')
        last_modified = os.path.getmtime(DB_CSV)
        print(f"Saved {len(db_cache)} keywords to CSV")

def init_db():
    """Initialize database from legacy CSV"""
    global db_cache
    print("Initializing CSV Database...")

    # Load existing or create new
    db_cache = load_db_cache()

    # Import from legacy CSV if exists and DB is empty
    if os.path.exists(LEGACY_CSV) and len(db_cache) == 0:
        try:
            # Try UTF-8 first, fallback to latin1
            try:
                legacy_df = pd.read_csv(LEGACY_CSV, encoding='utf-8-sig')
            except:
                legacy_df = pd.read_csv(LEGACY_CSV, encoding='latin1')

            # Normalize column names
            legacy_df.columns = legacy_df.columns.str.strip().str.lower()

            # Find keyword column
            kw_col = next((c for c in legacy_df.columns if 'keyword' in c), None)

            if kw_col:
                # Extract unique keywords
                keywords = legacy_df[kw_col].dropna().astype(str).str.strip().str.lower().unique()
                keywords = [k for k in keywords if k and k != 'nan']

                # Create dataframe
                new_data = pd.DataFrame({
                    'keyword': keywords,
                    'volume': '',
                    'type': '',
                    'status': 'Combined'
                })

                db_cache = pd.concat([db_cache, new_data], ignore_index=True)
                db_cache.drop_duplicates(subset=['keyword'], keep='first', inplace=True)
                save_db_cache()
                print(f"Imported {len(keywords)} keywords from legacy CSV")
        except Exception as e:
            print(f"Error importing legacy CSV: {e}")

    # Import from published CSV if exists
    if os.path.exists(PUBLISHED_CSV):
        try:
            # Try UTF-8 first, fallback to latin1
            try:
                published_df = pd.read_csv(PUBLISHED_CSV, encoding='utf-8-sig')
            except:
                published_df = pd.read_csv(PUBLISHED_CSV, encoding='latin1')

            # Normalize column names
            published_df.columns = published_df.columns.str.strip().str.lower()

            # Find relevant columns
            kw_col = next((c for c in published_df.columns if 'keyword' in c), None)
            type_col = next((c for c in published_df.columns if 'type' in c), None)
            vol_col = next((c for c in published_df.columns if 'volume' in c or 'vol' in c), None)

            if kw_col:
                # Extract keywords with their metadata
                published_df_clean = published_df[[kw_col]].copy()
                published_df_clean['keyword'] = published_df_clean[kw_col].astype(str).str.strip().str.lower()
                published_df_clean = published_df_clean[published_df_clean['keyword'] != '']
                published_df_clean = published_df_clean[published_df_clean['keyword'] != 'nan']

                # Add type and volume if available
                if type_col:
                    published_df_clean['type'] = published_df[type_col].fillna('').astype(str).str.strip()
                else:
                    published_df_clean['type'] = ''

                if vol_col:
                    published_df_clean['volume'] = published_df[vol_col].fillna('').astype(str).str.strip()
                else:
                    published_df_clean['volume'] = ''

                # Create dataframe with Published status
                new_published = pd.DataFrame({
                    'keyword': published_df_clean['keyword'],
                    'volume': published_df_clean['volume'],
                    'type': published_df_clean['type'],
                    'status': 'Published'
                })

                # Remove duplicates within published data
                new_published.drop_duplicates(subset=['keyword'], keep='first', inplace=True)

                # Merge with existing database
                db_cache = pd.concat([db_cache, new_published], ignore_index=True)
                db_cache.drop_duplicates(subset=['keyword'], keep='first', inplace=True)
                save_db_cache()
                print(f"Imported {len(new_published)} keywords from published CSV")
        except Exception as e:
            print(f"Error importing published CSV: {e}")

    print(f"CSV Database Ready: {len(db_cache)} keywords")

def clean_keyword(text):
    """Clean and normalize keyword"""
    t = str(text).strip().lower()
    return t if t and t != 'nan' else None

@app.route('/')
def index():
    return render_template('template.html')

@app.route('/process', methods=['POST'])
def process_file():
    """Ultra-fast CSV processing with in-memory operations"""
    if 'files' not in request.files:
        return jsonify({'error': 'No files'}), 400

    files = request.files.getlist('files')

    try:
        processed_data = []
        input_keywords_set = set()

        # Load database cache once
        db = load_db_cache()

        # Create lookup dictionary for ultra-fast matching (O(1) instead of O(n))
        db_lookup = dict(zip(db['keyword'], db['status']))

        # Process all uploaded files
        for file in files:
            filename = file.filename.lower()

            if not filename.endswith('.csv'):
                continue

            # Fast CSV reading with optimized settings
            try:
                df = pd.read_csv(file, encoding='utf-8-sig', dtype=str)
            except:
                file.seek(0)
                df = pd.read_csv(file, encoding='latin1', dtype=str)

            # Normalize columns
            df.columns = df.columns.str.strip().str.lower()

            # Find relevant columns
            col_kw = next((c for c in df.columns if 'keyword' in c), None)
            col_type = next((c for c in df.columns if 'type' in c), None)
            col_vol = next((c for c in df.columns if 'volume' in c or 'vol' in c), None)

            if col_kw:
                # Vectorized operations for speed
                df_clean = df[[col_kw]].copy()
                if col_type:
                    df_clean['type'] = df[col_type]
                else:
                    df_clean['type'] = ''

                if col_vol:
                    df_clean['volume'] = df[col_vol]
                else:
                    df_clean['volume'] = ''

                # Clean keywords (vectorized)
                df_clean['keyword'] = df_clean[col_kw].astype(str).str.strip().str.lower()
                df_clean = df_clean[df_clean['keyword'] != '']
                df_clean = df_clean[df_clean['keyword'] != 'nan']

                # Fill NaN values
                df_clean['type'] = df_clean['type'].fillna('').astype(str).str.strip()
                df_clean['volume'] = df_clean['volume'].fillna('').astype(str).str.strip()

                # Convert to records
                for _, row in df_clean.iterrows():
                    kw = row['keyword']
                    processed_data.append({
                        'keyword': kw,
                        'type': row['type'],
                        'volume': row['volume']
                    })
                    input_keywords_set.add(kw)

        if not processed_data:
            return jsonify({
                'data': [],
                'stats': {
                    'total': 0,
                    'unique': 0,
                    'file_dupe': 0,
                    'published_match': 0,
                    'combined_match': 0
                }
            })

        # Ultra-fast matching using dictionary lookup
        results = []
        seen = set()
        stats = {
            'total': len(processed_data),
            'unique': 0,
            'published_match': 0,
            'combined_match': 0,
            'file_dupe': 0
        }

        for item in processed_data:
            kw = item['keyword']
            status = "Unique"
            origin = "New"

            if kw in seen:
                status = "Duplicate (Internal)"
                origin = "File Internal"
                stats['file_dupe'] += 1
            elif kw in db_lookup:
                db_status = db_lookup[kw]
                status = f"Match: {db_status}"
                origin = db_status

                if 'Published' in db_status:
                    stats['published_match'] += 1
                else:
                    stats['combined_match'] += 1
            else:
                stats['unique'] += 1

            seen.add(kw)
            results.append({
                'keyword': kw,
                'type': item['type'],
                'volume': item['volume'],
                'status': status,
                'origin': origin
            })

        return jsonify({'data': results, 'stats': stats})

    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/save', methods=['POST'])
def save_to_db():
    """Save unique keywords to CSV database"""
    global db_cache

    data = request.json.get('keywords', [])
    if not data:
        return jsonify({'message': 'No unique data'}), 400

    try:
        db = load_db_cache()

        # Create new dataframe from incoming data
        new_df = pd.DataFrame([{
            'keyword': d['keyword'],
            'volume': d.get('volume', ''),
            'type': d.get('type', ''),
            'status': 'Draft'
        } for d in data])

        # Merge and remove duplicates (keeping existing entries)
        db_cache = pd.concat([db, new_df], ignore_index=True)
        db_cache.drop_duplicates(subset=['keyword'], keep='first', inplace=True)

        # Save to CSV
        save_db_cache()

        return jsonify({'message': f'Saved {len(data)} keywords!'})

    except Exception as e:
        return jsonify({'error': str(e)}), 500

def detect_source_from_file(filename, df):
    """Auto-detect source from filename or file structure"""
    filename_lower = filename.lower()

    # Check filename first
    if 'ai_studio' in filename_lower or 'ai studio' in filename_lower or 'aistudio' in filename_lower or 'ai-studio' in filename_lower:
        return 'Ai Studio'
    elif 'semrush' in filename_lower:
        return 'Semrush'
    elif 'ahref' in filename_lower or 'ahrefs' in filename_lower:
        return 'Ahref'
    elif 'google' in filename_lower or 'scrapper' in filename_lower or 'scraper' in filename_lower:
        return 'Google Scrapper'

    # Check file structure (columns) - exact matching first
    df_columns = list(df.columns)

    # Ai Studio has KW_COL_1, KW_COL_2, etc. pattern
    if any(str(col).startswith('KW_COL_') for col in df_columns):
        return 'Ai Studio'

    # Semrush has "Keywords" (capital K) and "Country_name"
    if 'Keywords' in df_columns and 'Country_name' in df_columns:
        return 'Semrush'

    # Ahref has "Keyword" column (capital K) - from image it shows "Keyword" not "keyword"
    if 'Keyword' in df_columns:
        return 'Ahref'

    # Google Scrapper has "Query" column
    if 'Query' in df_columns:
        return 'Google Scrapper'

    # Fallback case-insensitive checks
    columns_upper = [str(col).upper() for col in df_columns]

    if 'KEYWORDS' in columns_upper and 'COUNTRY_NAME' in columns_upper:
        return 'Semrush'

    if 'KEYWORD' in columns_upper:
        return 'Ahref'

    if 'QUERY' in columns_upper:
        return 'Google Scrapper'

    # Default fallback
    return 'Unknown'

@app.route('/merge_files', methods=['POST'])
def merge_files():
    """Merge multiple CSV files with auto-detection of source"""
    if 'files' not in request.files:
        return jsonify({'error': 'No files'}), 400

    files = request.files.getlist('files')

    try:
        # Use dictionary to track unique keywords (lowercase for comparison)
        unique_keywords = {}
        files_processed = 0
        sources_set = set()
        total_keywords_found = 0

        # Process all uploaded files
        for file in files:
            filename = file.filename
            filename_lower = filename.lower()

            if not filename_lower.endswith('.csv'):
                continue

            # Fast CSV reading with optimized settings
            try:
                df = pd.read_csv(file, encoding='utf-8-sig', dtype=str)
            except:
                file.seek(0)
                df = pd.read_csv(file, encoding='latin1', dtype=str)

            # Normalize columns
            df.columns = df.columns.str.strip()

            # Auto-detect source
            detected_source = detect_source_from_file(filename, df)
            sources_set.add(detected_source)
            print(f"File: {filename} -> Detected: {detected_source}, Columns: {list(df.columns)}")

            # Find keyword columns based on detected source
            kw_cols = []
            lang_col = None
            country_col = None

            if detected_source == 'Ai Studio':
                # Ai Studio format: KW_COL_1, KW_COL_2, KW_COL_3, KW_COL_4
                kw_cols = [col for col in df.columns if str(col).startswith('KW_COL_')]
                # Language and Country columns
                lang_col = next((c for c in df.columns if 'LANGUAGE' in str(c).upper()), None)
                country_col = next((c for c in df.columns if 'COUNTRY' in str(c).upper()), None)

            elif detected_source == 'Semrush':
                # Semrush format: "Keywords" column (exact match) + "Country_name" column
                # From image: Column D is "Keywords", Column A is "Country_name"
                if 'Keywords' in df.columns:
                    kw_cols = ['Keywords']
                else:
                    # Fallback
                    kw_col = next((c for c in df.columns if 'keyword' in str(c).lower()), None)
                    if kw_col:
                        kw_cols = [kw_col]

                # Semrush has Country_name column
                if 'Country_name' in df.columns:
                    country_col = 'Country_name'
                else:
                    # Fallback
                    country_col = next((c for c in df.columns if 'country' in str(c).lower()), None)

                # Language column (if exists)
                lang_col = next((c for c in df.columns if 'language' in str(c).lower() and 'country' not in str(c).lower()), None)

            elif detected_source == 'Ahref':
                # Ahref format: "Keyword" column (capital K) - from image column B is "Keyword"
                if 'Keyword' in df.columns:
                    kw_cols = ['Keyword']
                else:
                    # Fallback case-insensitive
                    kw_col = next((c for c in df.columns if str(c).lower() == 'keyword'), None)
                    if kw_col:
                        kw_cols = [kw_col]

                # Ahref might have Country and Language columns
                lang_col = next((c for c in df.columns if 'language' in str(c).lower() and 'country' not in str(c).lower()), None)
                country_col = next((c for c in df.columns if 'country' in str(c).lower()), None)

            elif detected_source == 'Google Scrapper':
                # Google Scrapper format: "Query" column
                if 'Query' in df.columns:
                    kw_cols = ['Query']
                else:
                    # Fallback
                    kw_col = next((c for c in df.columns if 'query' in str(c).lower() or 'keyword' in str(c).lower()), None)
                    if kw_col:
                        kw_cols = [kw_col]

                # Google might have Country and Location columns
                lang_col = next((c for c in df.columns if 'language' in str(c).lower()), None)
                country_col = next((c for c in df.columns if 'country' in str(c).lower() or 'location' in str(c).lower()), None)

            else:
                # Unknown source - try generic keyword detection
                kw_col = next((c for c in df.columns if 'keyword' in str(c).lower() or 'query' in str(c).lower()), None)
                if kw_col:
                    kw_cols = [kw_col]
                lang_col = next((c for c in df.columns if 'language' in str(c).lower() and 'country' not in str(c).lower()), None)
                country_col = next((c for c in df.columns if 'country' in str(c).lower()), None)

            if not kw_cols:
                print(f"WARNING: No keyword columns found for {filename}")
                continue

            files_processed += 1
            print(f"Processing {filename}: Found {len(kw_cols)} keyword columns: {kw_cols}, Language col: {lang_col}, Country col: {country_col}")

            # Process each row
            for _, row in df.iterrows():
                language = row[lang_col].strip() if lang_col and pd.notna(row[lang_col]) else ''
                country = row[country_col].strip() if country_col and pd.notna(row[country_col]) else ''

                # Merge all keyword columns
                for kw_col in kw_cols:
                    keyword = str(row[kw_col]).strip() if pd.notna(row[kw_col]) else ''

                    # Skip empty or 'nan' keywords
                    if keyword and keyword.lower() != 'nan':
                        total_keywords_found += 1
                        # Use lowercase keyword as key to avoid duplicates
                        keyword_key = keyword.lower()

                        # Only add if not already present (keeps first occurrence)
                        if keyword_key not in unique_keywords:
                            unique_keywords[keyword_key] = {
                                'source': detected_source,
                                'language': language,
                                'country': country,
                                'keyword': keyword  # Keep original case
                            }

        if not unique_keywords:
            return jsonify({
                'data': [],
                'stats': {
                    'total_keywords': 0,
                    'unique_keywords': 0,
                    'duplicates_removed': 0,
                    'files_processed': 0,
                    'unique_sources': 0
                }
            })

        # Convert dictionary to list
        merged_results = list(unique_keywords.values())
        duplicates_removed = total_keywords_found - len(unique_keywords)

        return jsonify({
            'data': merged_results,
            'stats': {
                'total_keywords': total_keywords_found,
                'unique_keywords': len(unique_keywords),
                'duplicates_removed': duplicates_removed,
                'files_processed': files_processed,
                'unique_sources': len(sources_set)
            }
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/get_db_types', methods=['GET'])
def get_db_types():
    """Get unique types from database"""
    try:
        db = load_db_cache()

        # Filter out empty and NaN values, ensure all are strings
        types = db['type'].dropna().astype(str).unique().tolist()
        types = [t for t in types if t and t.strip() and t.lower() != 'nan']

        return jsonify(sorted(types))
    except Exception as e:
        print(f"Error in get_db_types: {e}")
        return jsonify([])

@app.route('/get_db', methods=['GET'])
def get_db_data():
    """Ultra-fast database filtering with pandas and pagination"""
    try:
        status = request.args.get('status', 'All')
        type_filter = request.args.get('type', 'All')
        volume_filter = request.args.get('volume', 'All')
        search = request.args.get('search', '').strip().lower()
        page = int(request.args.get('page', 1))
        per_page = int(request.args.get('per_page', 100))

        # Load cache
        db = load_db_cache()

        # Handle empty database
        if len(db) == 0:
            return jsonify({
                'data': [],
                'total': 0,
                'page': 1,
                'per_page': per_page,
                'total_pages': 0
            })

        # Fast filtering with pandas boolean indexing
        filtered = db.copy()

        if status != 'All':
            filtered = filtered[filtered['status'] == status]

        if type_filter != 'All':
            filtered = filtered[filtered['type'] == type_filter]

        if volume_filter != 'All':
            filtered = filtered[filtered['volume'] == volume_filter]

        if search:
            filtered = filtered[filtered['keyword'].str.contains(search, case=False, na=False)]

        # Get total count before pagination
        total_records = len(filtered)
        total_pages = (total_records + per_page - 1) // per_page  # Ceiling division

        # Apply pagination
        start_idx = (page - 1) * per_page
        end_idx = start_idx + per_page
        filtered = filtered.iloc[start_idx:end_idx]

        # CRITICAL: Ensure no NaNs before serialization
        filtered = filtered.fillna('')

        # Convert to records (optimized)
        results = filtered.to_dict('records')

        return jsonify({
            'data': results,
            'total': total_records,
            'page': page,
            'per_page': per_page,
            'total_pages': total_pages
        })

    except Exception as e:
        print(f"Error in get_db_data: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    init_db()
    app.run(debug=True, port=5000)