"""The state of the rules by which a curriculum is put on the map (plan M4, V2): how its subject, grades,
stages and school forms are told, what is counted of it, and by which words it is searched. Kept with every
row they wrote but the words, which are written with the others, so that it can be told which rows an older
state wrote. Raised by one with every change of any of these rules - app/domain/subjects.py, grades.py,
school_forms.py, facets.py, app/db/facets.py -, of the counting, app/db/document_measures.py, or of the
words, app/db/section_words.py; python -m app.db.map_rules then writes anew what older ones wrote."""

from typing import Final

MAP_RULES: Final = 1
