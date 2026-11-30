CREATE TABLE IF NOT EXISTS dim_product (
    stock_code VARCHAR(32) PRIMARY KEY,
    description VARCHAR(255) NOT NULL
) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;

CREATE TABLE IF NOT EXISTS dim_customer (
    customer_id BIGINT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS dim_country (
    country VARCHAR(100) PRIMARY KEY
) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;

CREATE TABLE IF NOT EXISTS dim_date (
    sale_date DATE PRIMARY KEY,
    year_number SMALLINT NOT NULL,
    month_number TINYINT NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_sales (
    sale_id BINARY(32) PRIMARY KEY,
    invoice_no VARCHAR(32) NOT NULL,
    stock_code VARCHAR(32) NOT NULL,
    quantity INT NOT NULL,
    invoice_at DATETIME NOT NULL,
    sale_date DATE NOT NULL,
    unit_price DECIMAL(13,4) NOT NULL,
    customer_id BIGINT NOT NULL,
    country VARCHAR(100) NOT NULL,
    FOREIGN KEY (stock_code) REFERENCES dim_product (stock_code),
    FOREIGN KEY (customer_id) REFERENCES dim_customer (customer_id),
    FOREIGN KEY (country) REFERENCES dim_country (country),
    FOREIGN KEY (sale_date) REFERENCES dim_date (sale_date)
) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;

CREATE OR REPLACE VIEW sales_report AS
SELECT f.invoice_no, f.stock_code, p.description, f.quantity, f.invoice_at,
       f.sale_date, f.unit_price, f.customer_id, f.country,
       f.quantity * f.unit_price AS revenue
FROM fact_sales f JOIN dim_product p USING (stock_code);

CREATE OR REPLACE VIEW customer_rfm AS
WITH metrics AS (
    SELECT customer_id,
           DATEDIFF((SELECT MAX(sale_date) FROM fact_sales), MAX(sale_date)) AS recency_days,
           COUNT(DISTINCT invoice_no) AS frequency,
           SUM(quantity * unit_price) AS monetary
    FROM fact_sales GROUP BY customer_id
), scores AS (
    SELECT metrics.*,
           CEIL(5 * CUME_DIST() OVER (ORDER BY recency_days DESC)) AS r_score,
           CEIL(5 * CUME_DIST() OVER (ORDER BY frequency)) AS f_score,
           CEIL(5 * CUME_DIST() OVER (ORDER BY monetary)) AS m_score
    FROM metrics
)
SELECT scores.*,
       CASE WHEN r_score <= 2 AND m_score >= 4 THEN 'High value at risk'
            WHEN r_score >= 4 AND f_score >= 4 AND m_score >= 4 THEN 'Champions'
            ELSE 'Other' END AS segment
FROM scores;
