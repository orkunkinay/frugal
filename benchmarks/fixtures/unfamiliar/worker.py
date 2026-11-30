import psycopg

def summaries(db, ids):
    for item in ids:
        db.execute("SELECT title FROM items WHERE id = %s", [item])

def billed(client):
    return client.messages.create(model="fixture")

def run(f, items):
    for item in items:
        f(item)
