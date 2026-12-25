# StoreFlow — Sales & Inventory Management System

A portfolio-ready Python application for managing products, orders, stock movements, invoices and business reports.

## Features

- Dashboard with sales KPIs, sales trend and category inventory chart
- Product creation, editing and guarded deletion
- Order creation with stock validation and automatic inventory deduction
- Stock-in / stock-out adjustments with movement history
- Low-stock alerts
- PDF invoice generation
- Excel workbook export (Products, Orders, Stock Movements)
- Activity log
- SQLite persistence; no external database server required
- Demo data is inserted automatically on first launch

## Technology

- Python 3.10+
- Streamlit
- SQLite
- Pandas
- ReportLab
- OpenPyXL

## Run locally

1. Install Python 3.10 or newer.
2. Extract this ZIP archive.
3. Open a terminal in the extracted project folder.
4. Create and activate a virtual environment (recommended):

   **Windows PowerShell**
   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   **macOS / Linux**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

5. Install dependencies:

   ```bash
   python -m pip install -r requirements.txt
   ```

6. Start the application:

   ```bash
   streamlit run app.py
   ```

7. Open the local URL shown in the terminal (normally http://localhost:8501).

## Demo workflow

1. Open **Products** and review the seeded sample products.
2. Open **Orders**, create a test order and observe the stock decrease.
3. Download the order's PDF invoice.
4. Open **Stock Control** and record a stock receipt.
5. Open **Reports & Export** and download the Excel workbook.
6. Review **Activity Log** for recorded operations.

## Data and safety notes

- The SQLite database is created at `data/store.db` on first run.
- Demo records are sample data, not real customer or business information.
- This portfolio version is intended for local demonstration. It does not include authentication, online payment processing, tax compliance, multi-user concurrency controls, or cloud deployment.
- Back up `data/store.db` before replacing or deleting project files.
- Do not add real customer personal information to a public portfolio copy.

## Project structure

```text
Sales-Inventory-Management-System/
├── app.py
├── requirements.txt
├── README.md
├── .gitignore
└── data/
    └── .gitkeep
```

## Portfolio summary

StoreFlow demonstrates practical Python development across CRUD operations, relational data modelling, transactional stock updates, validation, reporting, file generation and a web-based management interface.
