-- Run against your target MySQL database (e.g. `USE swiggy;` locally, or your cloud MYSQL_DATABASE).

CREATE TABLE IF NOT EXISTS College_Master (
    College_ID INT AUTO_INCREMENT PRIMARY KEY,
    College_Name VARCHAR(150) NOT NULL,
    College_Code VARCHAR(30) NOT NULL UNIQUE,
    Address VARCHAR(255) NOT NULL,
    City VARCHAR(100) NOT NULL
);

CREATE TABLE IF NOT EXISTS Student_Master (
    Stu_ID INT AUTO_INCREMENT PRIMARY KEY,
    Name VARCHAR(120) NOT NULL,
    Email VARCHAR(150) NOT NULL UNIQUE,
    Mob_No VARCHAR(20) NOT NULL,
    College_Name VARCHAR(150) NOT NULL,
    Password VARCHAR(255) NOT NULL
);

CREATE TABLE IF NOT EXISTS Restaurant_Master (
    Restaurant_ID INT AUTO_INCREMENT PRIMARY KEY,
    Restaurant_Name VARCHAR(150) NOT NULL,
    City VARCHAR(100) NOT NULL,
    Address VARCHAR(255) DEFAULT '',
    Rating DECIMAL(2,1) DEFAULT 4.2
);

CREATE TABLE IF NOT EXISTS Menu_Master (
    Food_ID INT AUTO_INCREMENT PRIMARY KEY,
    Restaurant_ID INT NOT NULL,
    Food_Name VARCHAR(150) NOT NULL,
    Category VARCHAR(80) NOT NULL,
    Price DECIMAL(10,2) NOT NULL,
    CONSTRAINT fk_menu_restaurant
        FOREIGN KEY (Restaurant_ID) REFERENCES Restaurant_Master(Restaurant_ID)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS Order_Master (
    Order_ID INT AUTO_INCREMENT PRIMARY KEY,
    Stu_ID INT NOT NULL,
    Food_ID INT NOT NULL,
    Quantity INT NOT NULL,
    Slot_ID INT NOT NULL,
    Slot_Label VARCHAR(60) NOT NULL,
    Drop_Zone VARCHAR(100) NOT NULL,
    Food_Total DECIMAL(10,2) NOT NULL,
    Runner_Fee DECIMAL(10,2) NOT NULL,
    Total_Payable DECIMAL(10,2) NOT NULL,
    Status VARCHAR(30) NOT NULL DEFAULT 'Placed',
    Created_At TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_order_student
        FOREIGN KEY (Stu_ID) REFERENCES Student_Master(Stu_ID)
        ON DELETE CASCADE,
    CONSTRAINT fk_order_food
        FOREIGN KEY (Food_ID) REFERENCES Menu_Master(Food_ID)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS Timetable_Master (
    Entry_ID INT AUTO_INCREMENT PRIMARY KEY,
    Stu_ID INT NOT NULL,
    Day_Of_Week VARCHAR(15) NOT NULL,
    Subject_Name VARCHAR(150) NOT NULL,
    Start_Time TIME NOT NULL,
    End_Time TIME NOT NULL,
    Location VARCHAR(120) DEFAULT '',
    Entry_Type VARCHAR(30) NOT NULL DEFAULT 'Lecture',
    CONSTRAINT fk_timetable_student
        FOREIGN KEY (Stu_ID) REFERENCES Student_Master(Stu_ID)
        ON DELETE CASCADE
);
