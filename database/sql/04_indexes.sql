-- Supporting indexes for common lookups
USE MedicalStoreDB;
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.medicines') AND name = N'IX_medicines_name')
CREATE INDEX IX_medicines_name ON medicines(name);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.medicines') AND name = N'IX_medicines_category_id')
CREATE INDEX IX_medicines_category_id ON medicines(category_id);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.inventory_batches') AND name = N'IX_inventory_batches_medicine_expiry')
CREATE INDEX IX_inventory_batches_medicine_expiry
ON inventory_batches(medicine_id, expiry_date);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.inventory_batches') AND name = N'IX_inventory_batches_medicine_batch_expiry')
CREATE INDEX IX_inventory_batches_medicine_batch_expiry
ON inventory_batches(medicine_id, batch_number, expiry_date);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.purchases') AND name = N'IX_purchases_supplier_purchase_date')
CREATE INDEX IX_purchases_supplier_purchase_date
ON purchases(supplier_id, purchase_date);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.sales') AND name = N'IX_sales_sale_date')
CREATE INDEX IX_sales_sale_date ON sales(sale_date);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.sales') AND name = N'IX_sales_customer_id')
CREATE INDEX IX_sales_customer_id ON sales(customer_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.sales') AND name = N'IX_sales_user_id')
CREATE INDEX IX_sales_user_id ON sales(user_id);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.sale_items') AND name = N'IX_sale_items_sale_id')
CREATE INDEX IX_sale_items_sale_id ON sale_items(sale_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.sale_items') AND name = N'IX_sale_items_inventory_batch_id')
CREATE INDEX IX_sale_items_inventory_batch_id ON sale_items(inventory_batch_id);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.supplier_payments') AND name = N'IX_supplier_payments_purchase_id')
CREATE INDEX IX_supplier_payments_purchase_id
ON supplier_payments(purchase_id);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.return_items') AND name = N'IX_return_items_sale_item_id')
CREATE INDEX IX_return_items_sale_item_id
ON return_items(sale_item_id);

-- Optional lookup index for customer phone numbers
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.customers') AND name = N'IX_customers_phone')
CREATE INDEX IX_customers_phone ON customers(phone)
WHERE phone IS NOT NULL;
GO

-- Store-wide expiry and date filters cannot seek on medicine/supplier first.
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('dbo.inventory_batches') AND name='IX_batches_expiry')
CREATE NONCLUSTERED INDEX IX_batches_expiry ON dbo.inventory_batches(expiry_date, inventory_batch_id)
    INCLUDE (medicine_id, total_base_quantity, quarantined_quantity);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('dbo.purchases') AND name='IX_purchases_date')
CREATE NONCLUSTERED INDEX IX_purchases_date ON dbo.purchases(purchase_date, purchase_id)
    INCLUDE (supplier_id, total_amount);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('dbo.sales_returns') AND name='IX_returns_date')
CREATE NONCLUSTERED INDEX IX_returns_date ON dbo.sales_returns(return_date)
    INCLUDE (sale_id, total_amount);

-- Detail lookups and history in display order.
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('dbo.purchase_items') AND name='IX_purchase_items_purchase')
CREATE NONCLUSTERED INDEX IX_purchase_items_purchase ON dbo.purchase_items(purchase_id, purchase_item_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('dbo.sales_returns') AND name='IX_returns_sale_date')
CREATE NONCLUSTERED INDEX IX_returns_sale_date ON dbo.sales_returns(sale_id, return_date);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('dbo.return_items') AND name='IX_return_items_return')
CREATE NONCLUSTERED INDEX IX_return_items_return ON dbo.return_items(return_id, return_item_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('dbo.medicines') AND name='IX_medicines_active_name')
CREATE NONCLUSTERED INDEX IX_medicines_active_name ON dbo.medicines(is_active, name)
    INCLUDE (units_per_strip, strips_per_box);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('dbo.suppliers') AND name='IX_suppliers_active_name')
CREATE NONCLUSTERED INDEX IX_suppliers_active_name ON dbo.suppliers(name) WHERE is_active=1;
GO
