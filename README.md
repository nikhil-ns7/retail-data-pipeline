# Retail Data Pipeline & Customer Analytics

Load Online Retail transactions into a MySQL star schema, check that row counts
and revenue reconcile, and produce sales and customer segmentation data for Power BI.

```mermaid
flowchart LR
    CSV[Online Retail CSV] --> ETL[Python validation and deduplication]
    ETL --> Rejects[Rejected rows CSV]
    ETL --> MySQL[MySQL star schema]
    MySQL --> Reports[Sales and customer RFM CSVs]
    Reports --> BI[Power BI]
    Airflow -. triggers .-> ETL
```

## Run the sample with Docker Compose

1. Create a `.env` file containing `RETAIL_DB_PASSWORD=<local password>`. Use a
   new password for this development database.
2. Run `docker compose up --build -d` and open the Airflow UI at
   `http://localhost:8080`. The standalone setup prints the login credentials
   in `docker compose logs airflow`.
3. Enable and trigger `retail_refresh`. The task log prints the reconciliation
   summary. Run the DAG again to verify that the warehouse totals stay consistent.
4. Open the generated files in `output/`.

For a faster run without the Airflow UI, start MySQL with
`docker compose up -d --wait mysql` and execute the CLI in the Airflow image
with `docker compose run --rm airflow python /opt/retail/pipeline.py /opt/retail/data/sample.csv`.

The sample contains seven input rows. Four sales are loaded, one is a duplicate,
and two are rejected. Gross sales total 22.8750.

## Run against an existing MySQL 8.0 database

Create a dedicated database and grant your pipeline user privileges on that
database. The pipeline creates its tables and views on the first run and replaces
all rows in those tables on each successful refresh.

```powershell
python -m pip install -r requirements-dev.txt
$env:RETAIL_DB_PASSWORD = '<your database password>'
python pipeline.py data/sample.csv
python -m pytest
```

The connection defaults to `retail@127.0.0.1:3306/retail`. Set
`RETAIL_DB_HOST`, `RETAIL_DB_PORT`, `RETAIL_DB_USER`, or `RETAIL_DB_NAME`
to override the defaults.

## Use the full dataset

Place a CSV containing the Online Retail columns in `data/`. For a Latin-1
export with day-first, two-digit-year dates, run:

```powershell
python pipeline.py 'data/Online Retail.csv' --encoding latin-1 --date-format '%d/%m/%y %H:%M'
```

For Airflow, set `RETAIL_INPUT=/opt/retail/data/Online Retail.csv`,
`RETAIL_ENCODING=latin-1`, and `RETAIL_DATE_FORMAT=%d/%m/%y %H:%M` in `.env`,
then recreate the service with `docker compose up -d airflow`. Match the
date pattern to your export. Specify it explicitly for ambiguous dates.

The original CSV was verified against MySQL 8.0. The refresh accepted 392,690
sales out of 541,909 source rows, removed 5,194 duplicates, and rejected
144,025 rows. Gross sales reconciled to £8,886,657.0440. The customer export
contained 4,338 customers, of whom 343 were classified as high value at risk.

## Open the Power BI report

After a successful refresh, open
`power-bi/Retail Warehouse.pbip` in Power BI Desktop. Under **Transform data**
and **Edit parameters**, set **OutputFolder** to the absolute path of this
project's `output` directory, then refresh. The report has separate pages for
retail sales and customer segments. Power BI Desktop loads the report and
semantic model together from the project. [Microsoft Power BI project documentation](https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-overview)

## Data model and reporting

- `fact_sales` stores one row per distinct normalized sale line and references
  product, customer, country, and calendar date dimensions. The duplicate key
  uses the invoice, product, quantity, timestamp, price, customer, and country.
- Cancellations, missing customer IDs, nonpositive quantities or prices, and
  malformed values appear in `rejected.csv`. The reporting population is
  identified customers with valid positive sales.
- The refresh replaces the warehouse rows in one transaction. It compares the
  warehouse row count and fixed-point gross revenue to the accepted source rows
  before committing.
- `customer_rfm.csv` calculates recency relative to the latest sale date, frequency
  by distinct invoices, and monetary value by gross sales. SQL percentile ranks
  score each metric, keeping tied values together. A customer is classified as
  high value at risk when recency scores 1–2 and monetary value scores 4–5.
- Import `sales_report.csv` and `customer_rfm.csv` into Power BI. Use the sales
  file for gross revenue, orders, and trends. Use the customer file for segment
  counts and the high-value-at-risk customer list.
