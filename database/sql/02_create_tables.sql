-- Pharmacy Management System
-- Table definitions: columns, primary keys, and column-level defaults.
-- Foreign keys, UNIQUE constraints, CHECK constraints: 03_constraints.sql
-- Supporting indexes: 04_indexes.sql

USE MedicalStoreDB;
GO

IF OBJECT_ID(N'dbo.categories', N'U') IS NULL
CREATE TABLE categories (
    category_id INT IDENTITY(1,1) NOT NULL PRIMARY KEY CLUSTERED,
    name VARCHAR(100) NOT NULL,
    description NVARCHAR(MAX) NULL,
    created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

IF OBJECT_ID(N'dbo.medicines', N'U') IS NULL
CREATE TABLE medicines (
    medicine_id INT IDENTITY(1,1) NOT NULL PRIMARY KEY CLUSTERED,
    category_id INT NULL,
    name NVARCHAR(150) NOT NULL,
    manufacturer NVARCHAR(150) NULL,
    units_per_strip INT NOT NULL,
    strips_per_box INT NOT NULL,
    selling_price_per_unit DECIMAL(12,2) NOT NULL,
    selling_price_per_strip DECIMAL(12,2) NOT NULL,
    selling_price_per_box DECIMAL(12,2) NOT NULL,
    tax_percent DECIMAL(5,2) NOT NULL DEFAULT 0,
    minimum_stock INT NOT NULL DEFAULT 0,
    prescription_required BIT NOT NULL DEFAULT 0,
    is_active BIT NOT NULL DEFAULT 1,
    created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_medicines_units_per_strip CHECK (units_per_strip > 0),
    CONSTRAINT CK_medicines_strips_per_box CHECK (strips_per_box > 0),
    CONSTRAINT CK_medicines_selling_price_unit CHECK (selling_price_per_unit >= 0),
    CONSTRAINT CK_medicines_selling_price_strip CHECK (selling_price_per_strip >= 0),
    CONSTRAINT CK_medicines_selling_price_box CHECK (selling_price_per_box >= 0),
    CONSTRAINT CK_medicines_tax_percent CHECK (tax_percent BETWEEN 0 AND 100),
    CONSTRAINT CK_medicines_minimum_stock CHECK (minimum_stock >= 0)
);
GO

IF OBJECT_ID(N'dbo.suppliers', N'U') IS NULL
CREATE TABLE suppliers (
    supplier_id INT IDENTITY(1,1) NOT NULL PRIMARY KEY CLUSTERED,
    name NVARCHAR(150) NOT NULL,
    phone VARCHAR(30) NULL,
    address NVARCHAR(MAX) NULL,
    company NVARCHAR(150) NULL,
    contact_person NVARCHAR(100) NULL,
    is_active BIT NOT NULL DEFAULT 1,
    created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

IF OBJECT_ID(N'dbo.users', N'U') IS NULL
CREATE TABLE users (
    user_id INT IDENTITY(1,1) NOT NULL PRIMARY KEY CLUSTERED,
    username VARCHAR(50) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    full_name NVARCHAR(100) NULL,
    role VARCHAR(20) NOT NULL,
    is_active BIT NOT NULL DEFAULT 1,
    License_number VARCHAR(50) NULL,
    Counter_No INT NULL,
    created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

IF OBJECT_ID(N'dbo.purchases', N'U') IS NULL
CREATE TABLE purchases (
    purchase_id INT IDENTITY(1,1) NOT NULL PRIMARY KEY CLUSTERED,
    supplier_id INT NOT NULL,
    user_id INT NOT NULL,
    invoice_number VARCHAR(50) NOT NULL,
    purchase_date DATE NOT NULL,
    total_amount DECIMAL(12,2) NOT NULL,
    payment_status VARCHAR(10) NOT NULL,
    created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_purchases_total_amount CHECK (total_amount >= 0),
    CONSTRAINT CK_purchases_payment_status CHECK (payment_status IN ('Unpaid', 'Partial', 'Paid'))
);
GO

IF OBJECT_ID(N'dbo.purchase_items', N'U') IS NULL
CREATE TABLE purchase_items (
    purchase_item_id INT IDENTITY(1,1) NOT NULL PRIMARY KEY CLUSTERED,
    purchase_id INT NOT NULL,
    medicine_id INT NOT NULL,
    quantity_boxes INT NOT NULL DEFAULT 0,
    quantity_strips INT NOT NULL DEFAULT 0,
    quantity_units INT NOT NULL DEFAULT 0,
    units_per_strip_snapshot INT NOT NULL,
    strips_per_box_snapshot INT NOT NULL,
    total_base_quantity INT NOT NULL,
    purchase_price_per_base_unit DECIMAL(12,4) NOT NULL,
    purchase_price_per_unit DECIMAL(16,4) NULL,
    purchase_price_per_strip DECIMAL(16,4) NULL,
    purchase_price_per_box DECIMAL(16,4) NULL,
    line_total DECIMAL(12,2) NOT NULL,
    created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_purchase_items_quantity_boxes CHECK (quantity_boxes >= 0),
    CONSTRAINT CK_purchase_items_quantity_strips CHECK (quantity_strips >= 0),
    CONSTRAINT CK_purchase_items_quantity_units CHECK (quantity_units >= 0),
    CONSTRAINT CK_purchase_items_units_per_strip CHECK (units_per_strip_snapshot > 0),
    CONSTRAINT CK_purchase_items_strips_per_box CHECK (strips_per_box_snapshot > 0),
    CONSTRAINT CK_purchase_items_total_base_quantity CHECK (total_base_quantity > 0),
    CONSTRAINT CK_purchase_items_purchase_price CHECK (purchase_price_per_base_unit >= 0),
    CONSTRAINT CK_purchase_items_line_total CHECK (line_total >= 0)
);
GO

IF OBJECT_ID(N'dbo.inventory_batches', N'U') IS NULL
CREATE TABLE inventory_batches (
    inventory_batch_id INT IDENTITY(1,1) NOT NULL PRIMARY KEY CLUSTERED,
    medicine_id INT NOT NULL,
    purchase_item_id INT NOT NULL,
    batch_number VARCHAR(50) NOT NULL,
    expiry_date DATE NOT NULL,
    total_base_quantity INT NOT NULL DEFAULT 0,
    quarantined_quantity INT NOT NULL DEFAULT 0,
    created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_inventory_batches_total_quantity CHECK (total_base_quantity >= 0),
    CONSTRAINT CK_inventory_batches_quarantined_quantity CHECK (quarantined_quantity >= 0),
    CONSTRAINT CK_inventory_batches_quarantine_limit CHECK (quarantined_quantity <= total_base_quantity)
);
GO

IF OBJECT_ID(N'dbo.customers', N'U') IS NULL
CREATE TABLE customers (
    customer_id INT IDENTITY(1,1) NOT NULL PRIMARY KEY CLUSTERED,
    name NVARCHAR(100) NOT NULL,
    phone VARCHAR(30) NULL,
    address NVARCHAR(MAX) NULL,
    created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

IF OBJECT_ID(N'dbo.sales', N'U') IS NULL
CREATE TABLE sales (
    sale_id INT IDENTITY(1,1) NOT NULL PRIMARY KEY CLUSTERED,
    user_id INT NOT NULL,
    customer_id INT NULL,
    sale_date DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    subtotal DECIMAL(12,2) NOT NULL,
    discount DECIMAL(12,2) NOT NULL DEFAULT 0,
    tax_amount DECIMAL(12,2) NOT NULL DEFAULT 0,
    total_amount DECIMAL(12,2) NOT NULL,
    payment_method VARCHAR(10) NOT NULL,
    created_at DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    updated_at DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    CONSTRAINT CK_sales_subtotal CHECK (subtotal >= 0),
    CONSTRAINT CK_sales_discount CHECK (discount >= 0 AND discount <= subtotal),
    CONSTRAINT CK_sales_tax_amount CHECK (tax_amount >= 0),
    CONSTRAINT CK_sales_total_amount CHECK (total_amount >= 0),
    CONSTRAINT CK_sales_payment_method CHECK (payment_method IN ('Cash', 'Card', 'Online'))
);
GO

IF OBJECT_ID(N'dbo.sale_items', N'U') IS NULL
CREATE TABLE sale_items (
    sale_item_id INT IDENTITY(1,1) NOT NULL PRIMARY KEY CLUSTERED,
    sale_id INT NOT NULL,
    inventory_batch_id INT NOT NULL,
    quantity_boxes INT NOT NULL DEFAULT 0,
    quantity_strips INT NOT NULL DEFAULT 0,
    quantity_units INT NOT NULL DEFAULT 0,
    units_per_strip_snapshot INT NOT NULL,
    strips_per_box_snapshot INT NOT NULL,
    total_base_quantity INT NOT NULL,
    price_per_box DECIMAL(12,2) NOT NULL,
    price_per_strip DECIMAL(12,2) NOT NULL,
    price_per_unit DECIMAL(12,2) NOT NULL,
    line_total DECIMAL(12,2) NOT NULL,
    discount_amount DECIMAL(12,2) NOT NULL DEFAULT 0,
    tax_percent DECIMAL(5,2) NOT NULL,
    tax_amount DECIMAL(12,2) NOT NULL DEFAULT 0,
    created_at DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    CONSTRAINT CK_sale_items_quantity_boxes CHECK (quantity_boxes >= 0),
    CONSTRAINT CK_sale_items_quantity_strips CHECK (quantity_strips >= 0),
    CONSTRAINT CK_sale_items_quantity_units CHECK (quantity_units >= 0),
    CONSTRAINT CK_sale_items_units_per_strip CHECK (units_per_strip_snapshot > 0),
    CONSTRAINT CK_sale_items_strips_per_box CHECK (strips_per_box_snapshot > 0),
    CONSTRAINT CK_sale_items_total_base_quantity CHECK (total_base_quantity > 0),
    CONSTRAINT CK_sale_items_price_per_box CHECK (price_per_box >= 0),
    CONSTRAINT CK_sale_items_price_per_strip CHECK (price_per_strip >= 0),
    CONSTRAINT CK_sale_items_price_per_unit CHECK (price_per_unit >= 0),
    CONSTRAINT CK_sale_items_line_total CHECK (line_total >= 0),
    CONSTRAINT CK_sale_items_discount CHECK (discount_amount >= 0),
    CONSTRAINT CK_sale_items_tax_percent CHECK (tax_percent BETWEEN 0 AND 100),
    CONSTRAINT CK_sale_items_tax_amount CHECK (tax_amount >= 0)
);
GO

IF OBJECT_ID(N'dbo.sales_returns', N'U') IS NULL
CREATE TABLE sales_returns (
    return_id INT IDENTITY(1,1) NOT NULL PRIMARY KEY CLUSTERED,
    sale_id INT NOT NULL,
    user_id INT NOT NULL,
    return_date DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    reason NVARCHAR(255) NULL,
    total_amount DECIMAL(12,2) NOT NULL DEFAULT 0,
    created_at DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    CONSTRAINT CK_sales_returns_total_amount CHECK (total_amount >= 0)
);
GO

IF OBJECT_ID(N'dbo.return_items', N'U') IS NULL
CREATE TABLE return_items (
    return_item_id INT IDENTITY(1,1) NOT NULL PRIMARY KEY CLUSTERED,
    return_id INT NOT NULL,
    sale_item_id INT NOT NULL,
    quantity_boxes INT NOT NULL DEFAULT 0,
    quantity_strips INT NOT NULL DEFAULT 0,
    quantity_units INT NOT NULL DEFAULT 0,
    total_base_quantity INT NOT NULL,
    refund_amount DECIMAL(12,2) NOT NULL,
    resellable BIT NULL,
    created_at DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    CONSTRAINT CK_return_items_quantity_boxes CHECK (quantity_boxes >= 0),
    CONSTRAINT CK_return_items_quantity_strips CHECK (quantity_strips >= 0),
    CONSTRAINT CK_return_items_quantity_units CHECK (quantity_units >= 0),
    CONSTRAINT CK_return_items_total_base_quantity CHECK (total_base_quantity > 0),
    CONSTRAINT CK_return_items_refund_amount CHECK (refund_amount >= 0)
);
GO

IF OBJECT_ID(N'dbo.supplier_payments', N'U') IS NULL
CREATE TABLE supplier_payments (
    payment_id INT IDENTITY(1,1) NOT NULL PRIMARY KEY CLUSTERED,
    purchase_id INT NOT NULL,
    user_id INT NOT NULL,
    amount DECIMAL(12,2) NOT NULL,
    payment_date DATE NOT NULL,
    payment_method VARCHAR(20) NOT NULL,
    reference_note NVARCHAR(255) NULL,
    created_at DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    CONSTRAINT CK_supplier_payments_amount CHECK (amount > 0),
    CONSTRAINT CK_supplier_payments_method
        CHECK (payment_method IN ('Cash', 'Bank Transfer', 'Cheque', 'Online'))
);
GO

