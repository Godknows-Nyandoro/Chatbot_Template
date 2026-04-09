-- Run with:
-- mysql --local-infile=1 -u <user> -p < "load_procurement.sql"
--
-- IMPORTANT:
-- 1) Update the file path inside LOAD DATA LOCAL INFILE to match your machine.
-- 2) This script targets schema: `ChainIQ Chat`

CREATE DATABASE IF NOT EXISTS `ChainIQ Chat`;
USE `ChainIQ Chat`;

DROP TABLE IF EXISTS `procurement`;

CREATE TABLE `procurement` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `req_number` BIGINT NULL,
  `order_number` BIGINT NULL,
  `req_creator` VARCHAR(255) NULL,
  `req_approver` VARCHAR(255) NULL,
  `creation_date` DATETIME NULL,
  `description` TEXT NULL,
  `type_of_req` VARCHAR(100) NULL,
  `org_id` INT NULL,
  `item_description` VARCHAR(255) NULL,
  `source_subinventory` VARCHAR(100) NULL,
  `destination_subinventory` VARCHAR(100) NULL,
  `unit_price` DECIMAL(18,8) NULL,
  `quantity` DECIMAL(18,4) NULL,
  `source_header_type_name` VARCHAR(255) NULL,
  `shipped_quantity` DECIMAL(18,4) NULL,
  `cancelled_quantity` DECIMAL(18,4) NULL,
  `released_status_name` VARCHAR(100) NULL,
  PRIMARY KEY (`id`),
  KEY `idx_req_number` (`req_number`),
  KEY `idx_order_number` (`order_number`),
  KEY `idx_creation_date` (`creation_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

LOAD DATA LOCAL INFILE '/Users/godknowsnyandoro/Desktop/Other Projects/chatBot_templete/Procurement.csv'
INTO TABLE `procurement`
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ','
ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES
(
  @req_number,
  @order_number,
  @req_creator,
  @req_approver,
  @creation_date,
  @description,
  @type_of_req,
  @org_id,
  @item_description,
  @source_subinventory,
  @destination_subinventory,
  @unit_price,
  @quantity,
  @source_header_type_name,
  @shipped_quantity,
  @cancelled_quantity,
  @released_status_name
)
SET
  `req_number` = NULLIF(@req_number, ''),
  `order_number` = NULLIF(@order_number, ''),
  `req_creator` = NULLIF(@req_creator, ''),
  `req_approver` = NULLIF(TRIM(@req_approver), ''),
  `creation_date` = CASE
    WHEN NULLIF(@creation_date, '') IS NULL THEN NULL
    ELSE STR_TO_DATE(@creation_date, '%c/%e/%Y %l:%i %p')
  END,
  `description` = NULLIF(@description, ''),
  `type_of_req` = NULLIF(@type_of_req, ''),
  `org_id` = NULLIF(@org_id, ''),
  `item_description` = NULLIF(@item_description, ''),
  `source_subinventory` = NULLIF(@source_subinventory, ''),
  `destination_subinventory` = NULLIF(@destination_subinventory, ''),
  `unit_price` = NULLIF(@unit_price, ''),
  `quantity` = NULLIF(@quantity, ''),
  `source_header_type_name` = NULLIF(@source_header_type_name, ''),
  `shipped_quantity` = NULLIF(@shipped_quantity, ''),
  `cancelled_quantity` = NULLIF(@cancelled_quantity, ''),
  `released_status_name` = NULLIF(@released_status_name, '');

SELECT COUNT(*) AS imported_rows FROM `procurement`;
