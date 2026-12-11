from translator.rag.index import retrieve


def test_rag_retrieves_ospf_doc() -> None:
    hits = retrieve("annoncer un réseau dans ospf network area", k=2)
    assert hits and "network" in hits[0]
