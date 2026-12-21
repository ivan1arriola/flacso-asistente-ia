"""La pausa de emergencia también frena los comentarios: ni respuesta privada ni pública."""

from dobles_comentarios import GENERO, ClienteFalso, _armar, _comentario, _correr


async def test_en_pausa_un_comentario_nuevo_no_se_contesta(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    consumidor.pausada = True
    try:
        await store.guardar([_comentario()])
        await _correr(consumidor)
        assert await store.estado("c1") == "ignored" and not cliente.enviados
    finally:
        await store.close()
        await sesiones.close()


async def test_en_pausa_lo_ya_preparado_tampoco_sale(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        await store.guardar([_comentario()])
        await consumidor.paso()  # prepara la respuesta
        assert await store.estado("c1") == "prepared"
        consumidor.pausada = True
        await _correr(consumidor)
        assert await store.estado("c1") == "ignored" and not cliente.enviados
    finally:
        await store.close()
        await sesiones.close()
