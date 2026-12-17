# 118 · Last year's revenue suddenly shrank after an employee deleted one old product category

## Problem
An employee of an online shop tidied up the category list and deleted "Garden". The admin
page said "1 category deleted". The next morning the finance report showed less revenue for
last year than the day before, although the books were closed.

The category was gone, and so were its products and **every sale of those products**. The
sales had to be restored from a backup.

The tests use a small copy of this shop: 4 garden products with 25 sales each, and 1 sale in
another category. Deleting "Garden" lowers the revenue from 2,020.00 to 20.00, and the
database still reports only **1** deleted row.

## Root cause
Every foreign key was declared `ON DELETE CASCADE`. This means "if the parent row is
deleted, delete the children too". The rule runs from table to table:

`categories -> products -> sold_lines`

Cascading is right when the child has no meaning without the parent, like the lines of a
shopping cart. A sale is different: it happened and must stay, whatever becomes of the
category. The rule had been copied from table to table without asking this question.

SQLite's row count does not include cascaded rows, and PostgreSQL's `DELETE` count does not
either, so nothing warned the employee.

## Solution
- The keys are now `ON DELETE RESTRICT`. The **database** refuses to delete a row that is
  still in use, so no script or admin tool can go around it.
- `delete_category` turns that refusal into a clear message: "category 1 still has 4
  products". It tries the delete instead of counting first, because a product could be
  added between the count and the delete.
- `move_products_and_delete` offers the way out. It moves the products and deletes the empty
  category in one transaction, so a failure changes nothing.

## Trade-offs
- Deleting now takes an extra step for the user. For data that others depend on, this is
  the point.
- Products that were sold can never be deleted this way. Give them an "archived" flag that
  hides them from the shop and keeps the history.
- Laws such as the GDPR can require real deletion of personal data. Plan that as its own
  process, for example by removing the customer's name from the sale.
- Changing the rule on an existing table needs a migration. In PostgreSQL the foreign key
  must be dropped and created again; in SQLite the table must be rebuilt.

## Run
```bash
python -m unittest -v test_solution.py
```
