-- Foreign keys, UNIQUE constraints, and remaining CHECK constraints
USE MedicalStoreDB;
GO

-- Categories -> Medicines
IF OBJECT_ID(N'dbo.FK_medicines_category') IS NULL
ALTER TABLE medicines
ADD CONSTRAINT FK_medicines_category
FOREIGN KEY (category_id) REFERENCES categories(category_id);
GO

-- Users and suppliers -> Purchases
IF OBJECT_ID(N'dbo.FK_purchases_supplier') IS NULL
ALTER TABLE purchases
ADD CONSTRAINT FK_purchases_supplier
FOREIGN KEY (supplier_id) REFERENCES suppliers(supplier_id);

IF OBJECT_ID(N'dbo.FK_purchases_user') IS NULL
ALTER TABLE purchases
ADD CONSTRAINT FK_purchases_user
FOREIGN KEY (user_id) REFERENCES users(user_id);

IF OBJECT_ID(N'dbo.UQ_purchases_supplier_invoice') IS NULL
ALTER TABLE purchases
ADD CONSTRAINT UQ_purchases_supplier_invoice
UNIQUE (supplier_id, invoice_number);
GO

-- Purchases and medicines -> Purchase items
IF OBJECT_ID(N'dbo.FK_purchase_items_purchase') IS NULL
ALTER TABLE purchase_items
ADD CONSTRAINT FK_purchase_items_purchase
FOREIGN KEY (purchase_id) REFERENCES purchases(purchase_id);

IF OBJECT_ID(N'dbo.FK_purchase_items_medicine') IS NULL
ALTER TABLE purchase_items
ADD CONSTRAINT FK_purchase_items_medicine
FOREIGN KEY (medicine_id) REFERENCES medicines(medicine_id);

IF OBJECT_ID(N'dbo.UQ_purchase_items_item_medicine') IS NULL
ALTER TABLE purchase_items
ADD CONSTRAINT UQ_purchase_items_item_medicine
UNIQUE (purchase_item_id, medicine_id);
GO

-- Purchase item -> Inventory batch, with medicine consistency
IF OBJECT_ID(N'dbo.UQ_inventory_batches_purchase_item') IS NULL
ALTER TABLE inventory_batches
ADD CONSTRAINT UQ_inventory_batches_purchase_item
UNIQUE (purchase_item_id);

IF OBJECT_ID(N'dbo.FK_inventory_batches_purchase_item_medicine') IS NULL
ALTER TABLE inventory_batches
ADD CONSTRAINT FK_inventory_batches_purchase_item_medicine
FOREIGN KEY (purchase_item_id, medicine_id)
REFERENCES purchase_items(purchase_item_id, medicine_id);
GO

-- Sales -> Users and optional Customers
IF OBJECT_ID(N'dbo.FK_sales_user') IS NULL
ALTER TABLE sales
ADD CONSTRAINT FK_sales_user
FOREIGN KEY (user_id) REFERENCES users(user_id);

IF OBJECT_ID(N'dbo.FK_sales_customer') IS NULL
ALTER TABLE sales
ADD CONSTRAINT FK_sales_customer
FOREIGN KEY (customer_id) REFERENCES customers(customer_id);
GO

-- Sale items -> Sales and Inventory batches
IF OBJECT_ID(N'dbo.FK_sale_items_sale') IS NULL
ALTER TABLE sale_items
ADD CONSTRAINT FK_sale_items_sale
FOREIGN KEY (sale_id) REFERENCES sales(sale_id);

IF OBJECT_ID(N'dbo.FK_sale_items_inventory_batch') IS NULL
ALTER TABLE sale_items
ADD CONSTRAINT FK_sale_items_inventory_batch
FOREIGN KEY (inventory_batch_id) REFERENCES inventory_batches(inventory_batch_id);
GO

-- Returns -> Sales and Users
IF OBJECT_ID(N'dbo.FK_sales_returns_sale') IS NULL
ALTER TABLE sales_returns
ADD CONSTRAINT FK_sales_returns_sale
FOREIGN KEY (sale_id) REFERENCES sales(sale_id);

IF OBJECT_ID(N'dbo.FK_sales_returns_user') IS NULL
ALTER TABLE sales_returns
ADD CONSTRAINT FK_sales_returns_user
FOREIGN KEY (user_id) REFERENCES users(user_id);
GO

-- Return items -> Return headers and original sale lines
IF OBJECT_ID(N'dbo.FK_return_items_return') IS NULL
ALTER TABLE return_items
ADD CONSTRAINT FK_return_items_return
FOREIGN KEY (return_id) REFERENCES sales_returns(return_id);

IF OBJECT_ID(N'dbo.FK_return_items_sale_item') IS NULL
ALTER TABLE return_items
ADD CONSTRAINT FK_return_items_sale_item
FOREIGN KEY (sale_item_id) REFERENCES sale_items(sale_item_id);
GO

-- Supplier payments -> Purchases and Users
IF OBJECT_ID(N'dbo.FK_supplier_payments_purchase') IS NULL
ALTER TABLE supplier_payments
ADD CONSTRAINT FK_supplier_payments_purchase
FOREIGN KEY (purchase_id) REFERENCES purchases(purchase_id);

IF OBJECT_ID(N'dbo.FK_supplier_payments_user') IS NULL
ALTER TABLE supplier_payments
ADD CONSTRAINT FK_supplier_payments_user
FOREIGN KEY (user_id) REFERENCES users(user_id);
GO

-- User constraints
IF OBJECT_ID(N'dbo.UQ_users_username') IS NULL
ALTER TABLE users
ADD CONSTRAINT UQ_users_username UNIQUE (username);

IF OBJECT_ID(N'dbo.CK_users_role') IS NULL
ALTER TABLE users
ADD CONSTRAINT CK_users_role
CHECK (role IN ('admin', 'cashier'));
GO
