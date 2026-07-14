# orders/models.py — the schema. Each class becomes a DB table via migrations.
# Sequelize analogy: sequelize.define(...) + associations, but the class IS the definition.
from django.db import models


class Customer(models.Model):
    name = models.CharField(max_length=100)  # VARCHAR(100)


class Order(models.Model):
    # ForeignKey = Sequelize belongsTo: creates a customer_id column.
    # related_name="orders" names the reverse side (customer.orders = hasMany).
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="orders")
    amount = models.DecimalField(max_digits=10, decimal_places=2)


class OrderItem(models.Model):
    # Reverse side (order.items) is the hasMany we'll prefetch in the fixed view.
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product_name = models.CharField(max_length=100)
