-- A run is an isolated mock service day. The latest one is shown here.
WITH selected AS (
  SELECT id, service_date FROM runs ORDER BY created DESC LIMIT 1
)
SELECT r.service_date, t.name AS technician, s."window" AS start_hour_ist,
       v.id AS visit, c.name AS customer, v.status, v.reason
FROM selected r
JOIN reservations s ON s.run = r.id
JOIN technicians t ON t.run = s.run AND t.id = s.tech
JOIN visits v ON v.run = s.run AND v.id = s.id
JOIN customers c ON c.run = s.run AND c.id = s.id
ORDER BY t.id, s."window";
