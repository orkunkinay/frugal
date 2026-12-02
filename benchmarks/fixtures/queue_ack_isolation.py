"""Prototype individual queue acknowledgement after a durable outcome."""


def acknowledge_durable_messages(deliveries, perform):
    for delivery in deliveries:
        perform(delivery)
        delivery.ack()
