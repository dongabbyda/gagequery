"""MySQL behaviour the course relies on: (query, expected rows), or a string that the error message must contain.
test_content.py runs them through the build's verifier and test_app.py through the browser engine, so the two stay in step."""
CASES = [
    # numbers
    ("SELECT 7/2, '1/2', 100*3/4, 10-6/4", [[3.5, '1/2', 75, 8.5]]),
    ("SELECT ROUND(1234.5, -2), ROUND(-2.5), ROUND(1.005, 2), ROUND(0.0000001, 2), ROUND(2.5)", [[1200, -3, 1.01, 0, 3]]),
    ("SELECT MOD(7, 2), 7 MOD 2, -7 % 3, 7 DIV 2, 7.5 DIV 2, 1 + 9 DIV 2, MOD(5, 0)", [[1, 1, -1, 3, 3, 5, None]]),
    ("SELECT TRUNCATE(1.999, 1), TRUNCATE(-1.999, 1), TRUNCATE(1999, -2), CEILING(2.1), FORMAT(1234567.891, 2)", [[1.9, -1.9, 1900, 3, '1,234,567.89']]),
    ("SELECT GREATEST(1, 5, 3), LEAST(4, 2), GREATEST('a', 'c', 'b'), GREATEST(1, NULL)", [[5, 2, 'c', None]]),
    ("SELECT 2 * 7 DIV 3", 'brackets'),
    # dates
    ("SELECT CURDATE(), CURRENT_DATE, CURRENT_DATE(), NOW(), 'CURRENT_DATE'", [['2025-12-31', '2025-12-31', '2025-12-31', '2025-12-31 00:00:00', 'CURRENT_DATE']]),
    ("SELECT DATE_ADD('2024-01-31', INTERVAL 1 MONTH), DATE_SUB('2024-03-01', INTERVAL 1 DAY)", [['2024-02-29', '2024-02-29']]),
    ("SELECT DATE_ADD('2024-02-29', INTERVAL -1 YEAR), DATE_SUB('2025-01-15', INTERVAL 1 QUARTER), DATE_ADD('2025-01-01', INTERVAL 2*3 DAY)", [['2023-02-28', '2024-10-15', '2025-01-07']]),
    ("SELECT CURDATE() - INTERVAL 30 DAY, '2025-01-31' + INTERVAL 1 MONTH, DATE_ADD('2025-01-01 10:00:00', INTERVAL 90 MINUTE)", [['2025-12-01', '2025-02-28', '2025-01-01 11:30:00']]),
    ("SELECT COUNT(*) > 0 FROM orders WHERE order_date >= CURRENT_DATE - INTERVAL 1 YEAR AND order_date + INTERVAL 1 DAY > order_date", [[1]]),
    ("SELECT TIMESTAMPDIFF(MONTH, '2024-01-31', '2024-06-01'), TIMESTAMPDIFF(YEAR, '2000-06-15', '2025-06-14'), TIMESTAMPDIFF(DAY, '2025-01-10', '2025-01-01')", [[4, 24, -9]]),
    ("SELECT LAST_DAY('2024-02-10'), DAYOFWEEK('2025-03-04'), WEEK('2025-03-04'), DAYOFYEAR('2025-03-04'), WEEKDAY('2025-03-04')", [['2024-02-29', 3, 9, 63, 1]]),
    ("SELECT EXTRACT(YEAR FROM '2025-03-04'), EXTRACT(MONTH FROM '2025-03-04'), HOUR('2025-03-04 09:41:05'), SECOND('2025-03-04 09:41:05')", [[2025, 3, 9, 5]]),
    ("SELECT STR_TO_DATE('04/03/2025', '%d/%m/%Y'), STR_TO_DATE('March 4, 2025', '%M %e, %Y'), STR_TO_DATE('31/02/2025', '%d/%m/%Y')", [['2025-03-04', '2025-03-04', None]]),
    # text
    ("SELECT SUBSTRING_INDEX('a@b.com', '@', 1), SUBSTRING_INDEX('a.b.c', '.', -2), CHAR_LENGTH('abc'), RPAD('7', 3, '0')", [['a', 'b.c', 3, '700']]),
    ("SELECT COUNT(*) FROM customers WHERE country REGEXP '^u' AND country RLIKE 'a$' && country NOT REGEXP 'x'", [[16]]),
    ("SELECT GROUP_CONCAT(category_id SEPARATOR ' / ') FROM categories WHERE category_id < 4", [['1 / 2 / 3']]),
    ("SELECT GROUP_CONCAT(DISTINCT country SEPARATOR ', ') FROM customers WHERE country = 'usa'", [['USA']]),
    # names that look like operators are left alone
    ("SELECT 3 AS mod, 4 AS div", [[3, 4]]),
    # statements
    ("CREATE TABLE t (id INT AUTO_INCREMENT PRIMARY KEY, n VARCHAR(5), d DATE DEFAULT (CURRENT_DATE)) ENGINE=InnoDB AUTO_INCREMENT=1; INSERT INTO t (n) VALUES ('a'), ('b'); SELECT * FROM t", [[1, 'a', '2025-12-31'], [2, 'b', '2025-12-31']]),
    ("CREATE TABLE t (id INT UNSIGNED NOT NULL AUTO_INCREMENT, n INT, at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (id)); INSERT INTO t (n) VALUES (7); SELECT * FROM t", [[1, 7, '2025-12-31 00:00:00']]),
    ("CREATE TABLE t (id INT PRIMARY KEY, n INT); INSERT INTO t VALUES (1, 1); INSERT IGNORE INTO t VALUES (1, 9), (2, 2); INSERT INTO t (id, n) VALUES (1, 5) ON DUPLICATE KEY UPDATE n = n + VALUES(n); SELECT * FROM t ORDER BY id", [[1, 6], [2, 2]]),
    ("SELECT status, COUNT(*) FROM orders GROUP BY status WITH ROLLUP", 'WITH ROLLUP works in MySQL but is not available in GageQuery'),
    ("UPDATE orders o JOIN customers c ON c.customer_id = o.customer_id SET o.status = 'x'", 'UPDATE with JOIN'),
    ("DELETE FROM orders LIMIT 1", 'LIMIT in UPDATE or DELETE'),
    ("ALTER TABLE orders MODIFY COLUMN status VARCHAR(40)", 'MODIFY'),
]
# The browser's SQLite is newer than the one behind some Pythons, which cannot sort inside GROUP_CONCAT.
BROWSER_ONLY = [
    ("SELECT GROUP_CONCAT(category_id ORDER BY category_id DESC SEPARATOR ', ') FROM categories WHERE category_id < 4", [['3, 2, 1']]),
    ("SELECT GROUP_CONCAT(DISTINCT country ORDER BY country SEPARATOR '; ') FROM customers", [['Canada; Ireland; USA']]),
    ("SHOW DATABASES", 'SHOW TABLES'),
]
