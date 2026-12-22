from itertools import product

from app.services.knowledge_chunking_service import chunk_knowledge_text

PORTUGUESE_TEXT = """
A clinica oferece atendimento mediante agendamento previo.
Os pacientes devem chegar alguns minutos antes da consulta.
A equipe de recepcao pode ajudar com informacoes gerais.
Os documentos necessarios devem ser confirmados antes da visita.
O horario de funcionamento depende da unidade e da agenda.
""".strip()

ENGLISH_TEXT = """
The clinic provides medical appointments by prior scheduling.
Patients should arrive a few minutes before their appointment.
The reception team can help with general clinic information.
Required documents should be confirmed before visiting.
Opening hours depend on the clinic location and schedule.
""".strip()

sample_text = "\n\n".join([PORTUGUESE_TEXT, ENGLISH_TEXT] * 20)

chunk_sizes = [500, 1000, 1500, 2500]
overlaps = [100, 150, 250]

print("\nPART C - CHUNKING EXPERIMENT")
print("Sample characters:", len(sample_text))
print("-" * 85)

print(
    f"{'SIZE':<10}"
    f"{'OVERLAP':<12}"
    f"{'CHUNKS':<12}"
    f"{'AVG LENGTH':<15}"
    f"{'MAX LENGTH':<15}"
    f"{'VALID':<10}"
)

print("-" * 85)

for size, overlap in product(chunk_sizes, overlaps):
    chunks = chunk_knowledge_text(
        text=sample_text,
        chunk_size=size,
        chunk_overlap=overlap,
    )

    lengths = [len(chunk) for chunk in chunks]

    valid = bool(lengths) and all(length <= size for length in lengths)

    average_length = sum(lengths) / len(lengths) if lengths else 0
    max_length = max(lengths) if lengths else 0

    print(
        f"{size:<10}"
        f"{overlap:<12}"
        f"{len(chunks):<12}"
        f"{average_length:<15.2f}"
        f"{max_length:<15}"
        f"{'PASS' if valid else 'FAIL':<10}"
    )

print("-" * 85)
print("Experiment completed. No database changes were made.")
