-- Recommended performance indexes for TiDB Cloud (non-destructive, safe on existing data).
-- Run these statements in TiDB Cloud SQL Editor or mysql CLI against your database.

CREATE INDEX IF NOT EXISTS idx_menu_restaurant_id
    ON Menu_Master (Restaurant_ID);

CREATE INDEX IF NOT EXISTS idx_order_stu_id_order_id
    ON Order_Master (Stu_ID, Order_ID);

CREATE INDEX IF NOT EXISTS idx_timetable_stu_day_start
    ON Timetable_Master (Stu_ID, Day_Of_Week, Start_Time);

CREATE INDEX IF NOT EXISTS idx_student_name
    ON Student_Master (Name);
