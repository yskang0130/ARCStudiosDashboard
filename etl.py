import pandas as pd
from datetime import datetime
import os

# Function for Extracting Excel Sheets
def extract_excel_sheets(file_path):
  # Extracting dataset
  xls = pd.ExcelFile(file_path)

  # Sheets
  participant_df = pd.read_excel(xls, sheet_name="Participant")
  event_df = pd.read_excel(xls, sheet_name="Event")
  sales_df = pd.read_excel(xls, sheet_name="SalesOrder")
  shopping_cart_df = pd.read_excel(xls, sheet_name="ShoppingCart")

  return {
        "participant": participant_df,
        "event": event_df,
        "sales": sales_df,
        "cart": shopping_cart_df
    }

def transform_dimensions(dfs):
    participant_df = dfs["participant"]
    event_df = dfs["event"]
    sales_df = dfs["sales"]
    cart_df = dfs["cart"]

    # --DIMENSION TABLES--

    # DimDate (Used for EventDateKey and MonthlyDateKey, also including dates from shopping cart)
    # Combining dates from sales, event, and shopping cart to ensure all relevant dates are included
    all_dates = pd.concat([pd.to_datetime(sales_df['orderdate'], errors='coerce').dt.date,
                           pd.to_datetime(event_df['eventexpiredate'], errors='coerce').dt.date,
                           pd.to_datetime(cart_df['shoppingcartaddtime'], errors='coerce').dt.date,
                           pd.to_datetime(cart_df['shoppingcartfinishtime'], errors='coerce').dt.date]
                         ).drop_duplicates().to_frame(name='date')

    # Handle NaT values in the date column before creating other columns
    all_dates = all_dates.dropna(subset=['date']) # Drop rows where date is NaT

    DimDate = all_dates.copy()
    DimDate['year'] = pd.to_datetime(DimDate['date']).dt.year
    DimDate['quarter'] = pd.to_datetime(DimDate['date']).dt.quarter
    DimDate['month'] = pd.to_datetime(DimDate['date']).dt.month
    DimDate['day'] = pd.to_datetime(DimDate['date']).dt.day
    DimDate['dayofweek'] = pd.to_datetime(DimDate['date']).dt.dayofweek # Assuming DayofWeek is the numerical representation
    DimDate['dayname'] = pd.to_datetime(DimDate['date']).dt.day_name() # Adding DayName for clarity
    DimDate['monthname'] = pd.to_datetime(DimDate['date']).dt.month_name() # Adding MonthName for clarity
    DimDate['quartername'] = DimDate['quarter'].apply(lambda x: f'Q{x}') # Adding QuarterName for clarity
    DimDate['DateKey'] = DimDate['year'] * 10000 + DimDate['month'] * 100 + DimDate['day']
    DimDate = DimDate.sort_values('date').reset_index(drop=True)
    DimDate['DateKey'] = DimDate['DateKey'].astype('Int64') # Convert DateKey to integer


    # Reorder columns with DateKey first and select the specified columns
    DimDate = DimDate[['DateKey', 'date', 'year', 'monthname', 'dayname']]


    # DimStudent (Attributes: StudentID (PK), Gender, Nationality, T-Shirt Size, Dietary Pref, Age)
    DimStudent = participant_df[['studentid', 'studentgender', 'studentnationality', 'tshirt', 'dietary', 'Age']].drop_duplicates().reset_index(drop=True)
    DimStudent = DimStudent.rename(columns={'studentid': 'StudentID',
                                            'studentgender': 'Gender',
                                            'studentnationality': 'Nationality',
                                            'tshirt': 'T-Shirt Size',
                                            'dietary': 'Dietary Pref',
                                            'Age': 'Age'})
    # Convert StudentID to integer, coercing errors and filling resulting NaNs
    DimStudent['StudentID'] = pd.to_numeric(DimStudent['StudentID'], errors='coerce').astype('Int64') # Use nullable integer
    # Fill nulls in string columns with 'Unknown'
    for col in ['Gender', 'Nationality', 'T-Shirt Size', 'Dietary Pref']:
        DimStudent[col] = DimStudent[col].fillna('Unknown')
    # Fill nulls in Age, perhaps with a placeholder or mean/median if appropriate. Using -1 as placeholder for now.
    DimStudent['Age'] = DimStudent['Age'].fillna(-1).astype('Int64') # Fill NaN age with -1 and convert to nullable integer

    # Reorder columns with StudentID first
    student_cols = ['StudentID'] + [col for col in DimStudent.columns if col != 'StudentID']
    DimStudent = DimStudent[student_cols]


    # DimEvent (Attributes: EventID (PK), EventName, EventType, Location)
    # Assuming 'name' is EventName, 'eventdescription' is EventType, and a 'Location' needs to be derived or is missing.
    # Based on the output of the 'event' df, 'eventdescription' is 'london' or 'seoul', which could be the location.
    DimEvent = event_df[['eventid', 'name', 'eventdescription']].drop_duplicates().reset_index(drop=True)
    DimEvent = DimEvent.rename(columns={'eventid': 'EventID',
                                        'name': 'EventName',
                                        'eventdescription': 'Location'}) # Assuming eventdescription is Location
    DimEvent['EventType'] = 'Camp' # Assuming EventType is "Camp" based on the 'name' column content
    DimEvent['EventID'] = DimEvent['EventID'].astype('Int64') # Convert EventID to integer
    # Fill potential nulls in string columns
    for col in ['EventName', 'EventType', 'Location']:
         DimEvent[col] = DimEvent[col].fillna('Unknown')

    # Reorder columns with EventID first
    event_cols = ['EventID'] + [col for col in DimEvent.columns if col != 'EventID']
    DimEvent = DimEvent[event_cols]


    # DimPromotion (Attributes: PromoKey (PK), DiscountType, DiscountValue)
    promo_data = []
    # Ensure discount columns are numeric, fill NaNs/NaTs with 0
    discount_columns = ['bundlediscount', 'coupondiscount', 'giftcarddiscount', 'goldmemberdiscount', 'specialpricingdiscount']
    sales_df_numeric_discounts = sales_df[discount_columns].fillna(0).astype(float)

    for index, row in sales_df_numeric_discounts.iterrows():
        discounts = []
        if row['bundlediscount'] > 0:
            discounts.append('Bundle Discount')
        if row['coupondiscount'] > 0:
            discounts.append('Coupon Discount')
        if row['giftcarddiscount'] > 0:
            discounts.append('Gift Card Discount')
        if row['goldmemberdiscount'] > 0:
            discounts.append('Gold Member Discount')
        if row['specialpricingdiscount'] > 0:
            discounts.append('Special Pricing Discount')

        discount_type = ""
        if len(discounts) > 1:
            discount_type = "Multiple"
        elif len(discounts) == 1:
            discount_type = discounts[0]
        else:
            discount_type = "None"

        # Use the original sales_df row to get the total discount value if needed,
        # or sum the numeric discount values from the cleaned data. Let's sum the cleaned numeric values.
        total_discount_value = row.sum()

        promo_data.append({'DiscountType': discount_type, 'DiscountValue': total_discount_value})

    DimPromotion = pd.DataFrame(promo_data).drop_duplicates().reset_index(drop=True)
    DimPromotion['PromoKey'] = DimPromotion.index + 1 # Create PromoKey
    DimPromotion['PromoKey'] = DimPromotion['PromoKey'].astype('Int64') # Convert PromoKey to integer
    # Fill potential nulls in DiscountType (shouldn't be any with current logic, but good practice)
    DimPromotion['DiscountType'] = DimPromotion['DiscountType'].fillna('Unknown')
    # DiscountValue should be numeric, fill any potential NaNs with 0
    DimPromotion['DiscountValue'] = DimPromotion['DiscountValue'].fillna(0)

    # Reorder columns with PromoKey first
    promo_cols = ['PromoKey'] + [col for col in DimPromotion.columns if col != 'PromoKey']
    DimPromotion = DimPromotion[promo_cols]


    return {
        "DimDate": DimDate,
        "DimStudent": DimStudent,
        "DimEvent": DimEvent,
        "DimPromotion": DimPromotion,
    }

def create_fact_sales_finance_events(data, dimension_tables):
    sales_df = data["sales"]
    participant_df = data["participant"]
    event_df = data["event"].copy()
    DimEvent = dimension_tables["DimEvent"]
    DimPromotion = dimension_tables["DimPromotion"]
    DimDate = dimension_tables["DimDate"]

    # 3. Convert 'eventexpiredate' to datetime
    event_df['eventexpiredate'] = pd.to_datetime(event_df['eventexpiredate'], errors='coerce')

    # Merge sales with participant first to get eventid
    merged_sales_participant = pd.merge(sales_df, participant_df[['salesorderid', 'eventid', 'studentid']], on='salesorderid', how='left') # Include studentid here

    # 4. Merge with event using eventid
    merged_df = pd.merge(merged_sales_participant, event_df[['eventid', 'eventexpiredate']], on='eventid', how='left')

    # 5. Calculate total discount amount and handle NaNs
    discount_columns = ['bundlediscount', 'coupondiscount', 'giftcarddiscount', 'goldmemberdiscount', 'specialpricingdiscount']
    merged_df[discount_columns] = merged_df[discount_columns].fillna(0)
    merged_df['total_discount_amount'] = merged_df[discount_columns].sum(axis=1)

    # 6. Determine DiscountType
    def get_discount_type(row):
        discounts = []
        if row['bundlediscount'] > 0:
            discounts.append('Bundle Discount')
        if row['coupondiscount'] > 0:
            discounts.append('Coupon Discount')
        if row['giftcarddiscount'] > 0:
            discounts.append('Gift Card Discount')
        if row['goldmemberdiscount'] > 0:
            discounts.append('Gold Member Discount')
        if row['specialpricingdiscount'] > 0:
            discounts.append('Special Pricing Discount')

        if len(discounts) > 1:
            return "Multiple"
        elif len(discounts) == 1:
            return discounts[0]
        else:
            return "None"

    merged_df['DiscountType'] = merged_df.apply(get_discount_type, axis=1)

    # Rename 'total_discount_amount' to 'DiscountValue' for merging with DimPromotion
    merged_df = merged_df.rename(columns={'total_discount_amount': 'DiscountValue'})

    # 7. Merge with DimPromotion to get PromoKey
    # Merge on both 'DiscountType' and 'DiscountValue'
    FactSalesFinanceEvents = pd.merge(merged_df, DimPromotion[['PromoKey', 'DiscountType', 'DiscountValue']], on=['DiscountType', 'DiscountValue'], how='left')

    # 8. Create 'DateKey' for eventexpiredate
    FactSalesFinanceEvents['EventDateKey'] = pd.to_datetime(FactSalesFinanceEvents['eventexpiredate'], errors='coerce').dt.strftime('%Y%m%d')
    FactSalesFinanceEvents['EventDateKey'] = pd.to_numeric(FactSalesFinanceEvents['EventDateKey'], errors='coerce').astype('Int64')

    # 9. Select and rename columns - Reverted to original selection for FactSalesFinanceEvents
    FactSalesFinanceEvents = FactSalesFinanceEvents[[
        'salesorderid', # Keep salesorderid
        'salesorderstudentid', # Keep salesorderstudentid (will be renamed to StudentID)
        'eventid', # Keep eventid (will be renamed to EventID)
        'EventDateKey',
        'PromoKey',
        'totalamountbeforediscount',
        'totalamountpaid'
    ]]

    FactSalesFinanceEvents = FactSalesFinanceEvents.rename(columns={
        'salesorderid': 'SalesOrderID',
        'salesorderstudentid': 'StudentID',
        'eventid': 'EventID',
        'totalamountbeforediscount': 'TotalAmountBeforeDiscount',
        'totalamountpaid': 'TotalAmountPaid'
    })

    return FactSalesFinanceEvents

def create_fact_sales_finance_monthly(data, dimension_tables):
    sales_df = data["sales"]
    DimPromotion = dimension_tables["DimPromotion"]
    DimDate = dimension_tables["DimDate"]

    # 3. Ensure the discount columns in sales_df are numeric and handle missing values
    discount_columns = ['bundlediscount', 'coupondiscount', 'giftcarddiscount', 'goldmemberdiscount', 'specialpricingdiscount']
    sales_df[discount_columns] = sales_df[discount_columns].fillna(0).astype(float)

    # 4. Calculate the total discount amount for each sales record
    sales_df['total_discount_amount'] = sales_df[discount_columns].sum(axis=1)

    # 5. Determine the DiscountType for each sales record
    def get_discount_type(row):
        discounts = []
        if row['bundlediscount'] > 0:
            discounts.append('Bundle Discount')
        if row['coupondiscount'] > 0:
            discounts.append('Coupon Discount')
        if row['giftcarddiscount'] > 0:
            discounts.append('Gift Card Discount')
        if row['goldmemberdiscount'] > 0:
            discounts.append('Gold Member Discount')
        if row['specialpricingdiscount'] > 0:
            discounts.append('Special Pricing Discount')

        if len(discounts) > 1:
            return "Multiple"
        elif len(discounts) == 1:
            return discounts[0]
        else:
            return "None"

    sales_df['DiscountType'] = sales_df.apply(get_discount_type, axis=1)

    # Rename 'total_discount_amount' to 'DiscountValue' for merging with DimPromotion
    sales_df = sales_df.rename(columns={'total_discount_amount': 'DiscountValue'})

    # 6. Merge the sales_df with the DimPromotion table to get the PromoKey
    FactSalesFinanceMonthly = pd.merge(sales_df, DimPromotion[['PromoKey', 'DiscountType', 'DiscountValue']], on=['DiscountType', 'DiscountValue'], how='left')

    # 7. Convert the orderdate column to datetime objects
    FactSalesFinanceMonthly['orderdate'] = pd.to_datetime(FactSalesFinanceMonthly['orderdate'], errors='coerce')

    # 8. Create a 'DateKey' column from the orderdate
    FactSalesFinanceMonthly['OrderDateKey'] = FactSalesFinanceMonthly['orderdate'].dt.strftime('%Y%m%d')
    FactSalesFinanceMonthly['OrderDateKey'] = pd.to_numeric(FactSalesFinanceMonthly['OrderDateKey'], errors='coerce').astype('Int64') # Convert to nullable integer

    # 9. Select and rename the relevant columns for the FactSalesFinanceMonthly table
    FactSalesFinanceMonthly = FactSalesFinanceMonthly[[
        'salesorderid',
        'salesorderstudentid',
        'OrderDateKey',
        'PromoKey',
        'totalamountbeforediscount',
        'totalamountpaid'
    ]]

    FactSalesFinanceMonthly = FactSalesFinanceMonthly.rename(columns={
        'salesorderid': 'SalesOrderID',
        'salesorderstudentid': 'StudentID',
        'totalamountbeforediscount': 'TotalAmountBeforeDiscount',
        'totalamountpaid': 'TotalAmountPaid'
    })

    return FactSalesFinanceMonthly

def calculate_event_financial_metrics(FactSalesFinanceEvents, DimPromotion):
    # Merge the fact table with the promotion dimension table
    merged_df = pd.merge(FactSalesFinanceEvents, DimPromotion, on='PromoKey', how='left')

    # Group by EventID for event-level calculations
    event_agg = merged_df.groupby('EventID').agg(
        TotalTransactions=('SalesOrderID', 'count'),
        PromotionalTransactions=('DiscountType', lambda x: (x != 'None').sum()),
        EventRevenue=('TotalAmountPaid', 'sum')
    ).reset_index()

    # Calculate EventPromoPenetrationRate, handling division by zero
    event_agg['EventPromoPenetrationRate'] = (event_agg['PromotionalTransactions'] / event_agg['TotalTransactions']).fillna(0)

    # Select and rename columns for the final output
    event_financial_metrics = event_agg[['EventID', 'EventPromoPenetrationRate', 'EventRevenue']]

    return event_financial_metrics

def calculate_monthly_financial_metrics(FactSalesFinanceMonthly, DimPromotion):
    # 2. Merge FactSalesFinanceMonthly with DimPromotion on 'PromoKey'
    merged_df = pd.merge(FactSalesFinanceMonthly, DimPromotion, on='PromoKey', how='left')

    # 3. Extract month and year to create a 'MonthYear' column
    merged_df['MonthYear'] = pd.to_datetime(merged_df['OrderDateKey'], format='%Y%m%d').dt.strftime('%Y-%m')

    # 4. Group by 'MonthYear' and calculate aggregate metrics
    monthly_agg = merged_df.groupby('MonthYear').agg(
        TotalTransactions=('SalesOrderID', 'count'),
        PromotionalTransactions=('DiscountType', lambda x: (x != 'None').sum()),
        MonthlyRevenue=('TotalAmountPaid', 'sum')
    )

    # 5. Reset the index
    monthly_agg = monthly_agg.reset_index()

    # 6. Calculate MonthlyPromoPenetrationRate
    monthly_agg['MonthlyPromoPenetrationRate'] = (monthly_agg['PromotionalTransactions'] / monthly_agg['TotalTransactions']).fillna(0)

    # 7. Select and return the required columns
    monthly_financial_metrics = monthly_agg[['MonthYear', 'MonthlyPromoPenetrationRate', 'MonthlyRevenue']]

    return monthly_financial_metrics

def create_fact_event_engagement(data, dimension_tables):
    """
    Creates the FactEventEngagement table by linking participants to events
    and incorporating engagement metrics.
    """
    import pandas as pd

    participant_df = data["participant"].copy()
    event_df = data["event"].copy()
    DimStudent = dimension_tables["DimStudent"]
    DimEvent = dimension_tables["DimEvent"]
    DimDate = dimension_tables["DimDate"]

    # 1. Merge participant data with event data to link students to events
    # Use a left merge on eventid to keep all participants, even if event info is missing (though unlikely here)
    merged_engagement = pd.merge(participant_df, event_df[['eventid', 'eventexpiredate']], on='eventid', how='left')

    # 2. Identify repeat participants
    # We need to look at the original participant data to determine repeat participants across all events in the dataset
    student_event_counts = participant_df.groupby('studentid')['eventid'].nunique().reset_index()
    repeat_student_ids = student_event_counts[student_event_counts['eventid'] > 1]['studentid'].tolist()

    # 3. Add Repeat_Participant flag to the merged data
    merged_engagement['Repeat_Participant'] = merged_engagement['studentid'].apply(
        lambda x: 1 if x in repeat_student_ids else 0
    )

    # 4. Convert 'eventexpiredate' to datetime and create EventDateKey
    merged_engagement['eventexpiredate'] = pd.to_datetime(merged_engagement['eventexpiredate'], errors='coerce')
    merged_engagement['EventDateKey'] = merged_engagement['eventexpiredate'].dt.strftime('%Y%m%d')
    merged_engagement['EventDateKey'] = pd.to_numeric(merged_engagement['EventDateKey'], errors='coerce').astype('Int64')

    # 5. Calculate Event-level engagement metrics (EventSize, ParticipantRate, ParticipantIndex)
    # These calculations are similar to the beginning of the calculate_event_engagement_metrics function
    event_size = merged_engagement.groupby('eventid')['studentid'].nunique().reset_index()
    event_size = event_size.rename(columns={'studentid': 'EventSize'})

    total_students = DimStudent['StudentID'].nunique()
    participant_rate = event_size.copy()
    participant_rate['ParticipantRate'] = (
        (participant_rate['EventSize'] / total_students) * 100 if total_students > 0 else 0
    )

    # Repeat participant count per event for Participant Index calculation
    repeat_participant_count_per_event = (
        merged_engagement[
            merged_engagement['studentid'].isin(repeat_student_ids)
        ].groupby('eventid')['studentid'].count().reset_index()
        .rename(columns={'studentid': 'RepeatParticipantCountForIndex'})
    )

    participant_index_calc = pd.merge(event_size, repeat_participant_count_per_event, on='eventid', how='left').fillna(0)
    participant_index_calc['RepeatParticipantCountForIndex'] = participant_index_calc['RepeatParticipantCountForIndex'].astype(int)
    participant_index_calc['ParticipantIndex'] = participant_index_calc.apply(
        lambda row: (row['EventSize'] + row['RepeatParticipantCountForIndex']) / row['EventSize']
        if row['EventSize'] > 0 else 0, axis=1
    )
    participant_index_calc = participant_index_calc[['eventid', 'ParticipantIndex']]


    # 6. Merge the event-level metrics back into the main engagement dataframe
    FactEventEngagement = pd.merge(merged_engagement, event_size, on='eventid', how='left')
    FactEventEngagement = pd.merge(FactEventEngagement, participant_rate[['eventid', 'ParticipantRate']], on='eventid', how='left')
    FactEventEngagement = pd.merge(FactEventEngagement, participant_index_calc, on='eventid', how='left')


    # 7. Select and rename columns to form the final fact table
    FactEventEngagement = FactEventEngagement[[
        'eventparticipantid', # Use the existing participant ID as the unique identifier for this fact row
        'studentid',
        'eventid',
        'EventDateKey',
        'Repeat_Participant',
        'EventSize', # Include calculated event size
        'ParticipantRate', # Include calculated participant rate
        'ParticipantIndex' # Include calculated participant index
    ]]

    FactEventEngagement = FactEventEngagement.rename(columns={
        'eventparticipantid': 'EngagementID', # Rename to EngagementID as requested
        'studentid': 'StudentID',
        'eventid': 'EventID'
    })

    # Ensure key columns are of appropriate types
    FactEventEngagement['EngagementID'] = pd.to_numeric(FactEventEngagement['EngagementID'], errors='coerce').astype('Int64')
    FactEventEngagement['StudentID'] = pd.to_numeric(FactEventEngagement['StudentID'], errors='coerce').astype('Int64')
    FactEventEngagement['EventID'] = pd.to_numeric(FactEventEngagement['EventID'], errors='coerce').astype('Int64')


    return FactEventEngagement

def create_fact_shopping_cart(data, dimension_tables):
    """
    Creates the FactShoppingCart table including conversion metrics and dimension keys.
    Uses the provided benchmark code structure and user's specified columns.
    """
    import pandas as pd

    cart_df = data["cart"].copy()
    sales_df = data["sales"].copy()
    participant_df = data["participant"].copy()
    DimStudent = dimension_tables["DimStudent"]
    DimEvent = dimension_tables["DimEvent"]
    DimDate = dimension_tables["DimDate"]
    DimPromotion = dimension_tables["DimPromotion"]

    # Convert to datetime objects first for accurate time calculations
    cart_df['shoppingcartaddtime'] = pd.to_datetime(cart_df['shoppingcartaddtime'], errors='coerce')
    cart_df['shoppingcartfinishtime'] = pd.to_datetime(cart_df['shoppingcartfinishtime'], errors='coerce')
    sales_df['orderdate'] = pd.to_datetime(sales_df['orderdate'], errors='coerce')

    # Merge cart data with sales data on shoppingcartid to link carts to sales orders
    merged_cart_sales = pd.merge(cart_df, sales_df[['salesorderid', 'shoppingcartid', 'orderdate']], on='shoppingcartid', how='left')

    # Calculate Conversion Metrics
    merged_cart_sales['order_converted'] = merged_cart_sales['salesorderid'].apply(lambda x: 1 if pd.notna(x) else 0)
    # Calculate conversion_time as approximate minutes
    # If shoppingcartfinishtime is NaT, set conversion_time to 0
    merged_cart_sales['conversion_time_timedelta'] = merged_cart_sales['shoppingcartfinishtime'].fillna(merged_cart_sales['shoppingcartaddtime']) - merged_cart_sales['shoppingcartaddtime']
    merged_cart_sales['conversion_time'] = merged_cart_sales['conversion_time_timedelta'].dt.total_seconds().fillna(0) / 60


    def categorize_conversion_time(time_in_minutes):
        if pd.isna(time_in_minutes) or time_in_minutes == 0: # Handle both NaN from conversion_time and the new 0 case
            return 'Not Converted'
        elif time_in_minutes <= 10:
            return 'Low' # 0-10 mins
        elif time_in_minutes <= 1440: # 24 hours = 1440 minutes
            return 'Medium' # 10 mins - 24 hours
        else:
            return 'High' # > 24 hours


    merged_cart_sales['category_time_bucket'] = merged_cart_sales['conversion_time'].apply(categorize_conversion_time)

    # Create Date Key (based on add time) using DimDate
    merged_cart_sales['AddDate'] = merged_cart_sales['shoppingcartaddtime'].dt.date

    FactShoppingCart = pd.merge(
        merged_cart_sales,
        DimDate[['date', 'DateKey']],
        left_on='AddDate',
        right_on='date',
        how='left'
    ).rename(columns={'DateKey': 'DateKey'}).drop(columns=['date', 'AddDate'])


    # Include Dimension Keys (StudentID, EventID)
    # Merge with DimStudent on studentid from the original cart_df
    # Ensure studentid from original cart_df is used for merging
    # Use an inner merge here to include only records that match in both cart and participant
    cart_with_participant_event = pd.merge(cart_df[['shoppingcarteventid', 'studentid']].drop_duplicates(), participant_df[['studentid', 'eventid']].drop_duplicates(), on='studentid', how='inner')
    cart_with_participant_event = cart_with_participant_event.rename(columns={'eventid': 'EventID', 'studentid': 'StudentID'}) # Rename directly to EventID and StudentID
    cart_with_participant_event = cart_with_participant_event[['shoppingcarteventid', 'StudentID', 'EventID']]


    # Merge StudentID and EventID into FactShoppingCart based on shoppingcarteventid
    # Use an inner merge with the main FactShoppingCart to keep only records with matching StudentID and EventID
    FactShoppingCart = pd.merge(FactShoppingCart, cart_with_participant_event, on='shoppingcarteventid', how='inner')


    # Select and Rename Columns based on user's request - Removed salesorderid and totalamountpaid
    final_cols = [
        'shoppingcarteventid', # Unique identifier for cart events
        'ShoppingCartID', # Original shoppingcartid
        'StudentID',
        'EventID',
        'DateKey', # Single DateKey based on add time
        'order_converted',
        'conversion_time', # Include the new conversion_time column
        'category_time_bucket', # Renamed column
    ]

    # Ensure all final_cols exist in the DataFrame before selecting
    final_cols_existing = [col for col in final_cols if col in FactShoppingCart.columns]
    FactShoppingCart = FactShoppingCart[final_cols_existing]

    FactShoppingCart = FactShoppingCart.rename(columns={
        'shoppingcarteventid': 'ShoppingCartEventID',
        # Removed salesorderid renaming
    })

    # Ensure key columns are of appropriate types (using nullable integers)
    # Removed SalesOrderID from this list
    key_columns_to_int = [
        'ShoppingCartEventID', 'ShoppingCartID', 'StudentID', 'EventID',
        'DateKey'
    ]
    for col in key_columns_to_int:
         if col in FactShoppingCart.columns:
            # Convert to nullable integer first, then fillna(0) for non-nullable integer
            FactShoppingCart[col] = pd.to_numeric(FactShoppingCart[col], errors='coerce').astype('Int64').fillna(0).astype(int)


    # Ensure required columns are present, add if missing with default values
    required_cols = ['order_converted', 'conversion_time', 'category_time_bucket'] # Removed TotalAmountPaid
    for col in required_cols:
        if col not in FactShoppingCart.columns:
            if col == 'order_converted':
                FactShoppingCart[col] = 0
            elif col == 'conversion_time': # Handle conversion_time default
                FactShoppingCart[col] = 0.0
            elif col == 'category_time_bucket':
                 FactShoppingCart[col] = 'Unknown' # Or 'Not Applicable'

    # Fill any remaining NaN values in relevant columns
    for col in FactShoppingCart.columns:
        if FactShoppingCart[col].dtype == 'object' or FactShoppingCart[col].dtype.name == 'category':
            FactShoppingCart[col] = FactShoppingCart[col].fillna('Unknown')
        elif FactShoppingCart[col].dtype in ['float64', 'int64', 'Int64']: # Handle numeric types including nullable
            FactShoppingCart[col] = FactShoppingCart[col].fillna(0)


    return FactShoppingCart


def run_etl(excel_file_path):
    
    data = extract_excel_sheets(excel_file_path)

    dimension_tables = transform_dimensions(data)
    
    DimDate = dimension_tables["DimDate"]
    DimStudent = dimension_tables["DimStudent"]
    DimEvent = dimension_tables["DimEvent"]
    DimPromotion = dimension_tables["DimPromotion"]

    FactSalesFinanceEvents = create_fact_sales_finance_events(data, dimension_tables)

    FactSalesFinanceMonthly = create_fact_sales_finance_monthly(data, dimension_tables)

    event_metrics = calculate_event_financial_metrics(FactSalesFinanceEvents, dimension_tables['DimPromotion'])

    monthly_metrics = calculate_monthly_financial_metrics(FactSalesFinanceMonthly, dimension_tables['DimPromotion'])

    FactEventEngagement = create_fact_event_engagement(data, dimension_tables)

    FactShoppingCart = create_fact_shopping_cart(data, dimension_tables)
    
    return {
        "dim_date": DimDate,
        "dim_student": DimStudent,
        "dim_event": DimEvent,
        "dim_promo": DimPromotion,
        "fact_event_engagement": FactEventEngagement,
        "fact_sales_events": FactSalesFinanceEvents,
        "fact_sales_monthly": FactSalesFinanceMonthly,
        "fact_shopping_cart": FactShoppingCart,
        "event_metrics" : event_metrics,
        "monthly_metrics" : monthly_metrics
    }
