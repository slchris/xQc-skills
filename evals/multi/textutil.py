def slugify(text):
    return text.replace(" ", "-")  # bug: should lowercase and collapse spaces
