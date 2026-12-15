"""Mensajes inventados para el lector de Telegram. Ninguno procede de un canal real."""

MESSAGES: dict[str, str | None] = {
    # Formato A: zona y TP numerados
    "a_venta": (
        "7. GOLD SELL SETUP\n\nGold Sell Zone 2710 - 2714\nSL : 2719\nTP1 : 2705\nTP2 : 2700\nTP3 : 2695\nTP4 : Hold"
    ),
    "a_compra": "12) Gold buy setup\nGold Buy Zone 2640 - 2636\nSL : 2631\nTP1 : 2645\nTP2 : 2650\nTP3 : 2655",
    # Formato B: en español, con emojis
    "b_compra": (
        "🟢🟢 📈 NUEVA SEÑAL DE COMPRA 🟢🟢\n📊 Par: XAUUSD\n🎯 Zona de entrada: 2681.40 - 2677.15\n"
        "1️⃣ TP1: 2684.05\n2️⃣ TP2: 2687.90\n3️⃣ TP3: 2692.35\n🛑 SL: 2669.80"
    ),
    "b_venta": (
        "🔴🔴 📉 NUEVA SEÑAL DE VENTA 🔴🔴\n📊 Par: XAUUSD\n🎯 Zona de entrada: 2701.10 - 2705.60\n"
        "1️⃣ TP1: 2698.20\n2️⃣ TP2: 2694.70\n🛑 SL: 2712.90"
    ),
    # Formato C: aviso inmediato y después la ficha
    "c_aviso": "XAUUSD BUY NOW 2655",
    "c_compra": (
        "Direction BUY\nCurrency: XAUUSD\nENTRY : 2654-2650\n🤑TP1: 2656\n🤑TP2: 2658\n🤑TP3: 2661\n"
        "🤑TP4: 2665\n🤑TP5: 2670\n🛑 SL: 2647"
    ),
    "c_venta": "Direction: SHORT\nSymbol: XAU/USD\nENTRY : 2732\nTP1: 2729\nTP2: 2725\nSL: 2738",
    # Variantes de escritura
    "una_linea": "GOLD BUY 2661 TP 2666 SL 2655",
    "tps_sin_numero": "Gold sell @ 2690\nTPs: 2685 / 2680 / 2675\nStop Loss 2697",
    "tp_repetido_sin_numero": "XAUUSD BUY\nEntry 2600\nTP: 2604\nTP: 2609\nSL: 2594",
    "comas_de_miles": "GOLD BUY ZONE 2,650.50 - 2,646.25\nSL 2,640.75\nTP1 2,655.50\nTP2 2,660.25",
    "comas_decimales": "ORO COMPRA AHORA 2650,50\nS/L: 2644,25\nTP1: 2655,75\nTP2: 2661,10",
    "etiquetas_largas": (
        "GOLD SELL\nEntry price = 2715.5\nTake Profit 1 -> 2710\nTake-Profit 2 -> 2704.5\nStop-Loss -> 2722"
    ),
    "etiquetas_con_puntos": "XAU BUY\nOpen price 2680\nT.P.1: 2686\nT.P.2: 2691\nS.L: 2673",
    "targets": "Side: LONG\nAsset: GOLD\nEntry zone 2644 ~ 2640\nTarget 1: 2649\nTarget 2: 2655\nSL: 2634",
    "numeros_en_circulo": "GOLD BUY 2600 - 2596\nTP① 2604\nTP② 2608\nSL 2590",
    "sin_entrada": "GOLD SELL\nTP1: 2688\nTP2: 2683\nSL: 2699",
    "sin_instrumento": "SELL ZONE 2705 - 2709\nSL 2715\nTP1 2700\nTP2 2694",
    "sin_direccion_compra": "GOLD\nSL 2600\nTP1 2612\nTP2 2618",
    "sin_direccion_venta": "GOLD\nSL 2630\nTP1 2618\nTP2 2611",
    "sin_direccion_un_tp": "GOLD\nSL 2600\nTP1 2612",
    "lotes_no_son_entrada": "GOLD SELL 1 lot\nSL 2710\nTP1 2698\nTP2 2692",
    "espacio_duro": "GOLD BUY 2655\nSL 2648\nTP1 2660\nTP2 2665",
    "sl_en_el_borde": "GOLD BUY ZONE 2650 - 2645\nSL 2645\nTP1 2655\nTP2 2660",
    "oro_nombra_otro": "GOLD BUY 2650 (el DAX también sube)\nSL 2643\nTP1 2656\nTP2 2661",
    # Erratas que se toleran
    "errata_zona": "Gold Sell Zone 2724-320\nSL 2729\nTP1 2719\nTP2 2714",
    "errata_un_tp": "GOLD BUY ZONE 2650 - 2646\nSL 2640\nTP1 2655\nTP2 2660\nTP3 2641\nTP4 2670",
    "errata_entrada": "XAUUSD BUY ENTRY 265\nSL 2640\nTP1 2655\nTP2 2660",
    # Niveles incoherentes
    "invalido_sl": "GOLD BUY ZONE 2650 - 2646\nSL 2660\nTP1 2655\nTP2 2665",
    "invalido_sl_venta": "GOLD SELL ZONE 2650 - 2654\nSL 2640\nTP1 2645\nTP2 2635",
    "invalido_orden": "GOLD BUY ZONE 2650 - 2646\nSL 2640\nTP1 2670\nTP2 2660\nTP3 2655",
    "invalido_tp1": "GOLD BUY ZONE 2650 - 2646\nSL 2640\nTP1 2644\nTP2 2660",
    "invalido_separados": "GOLD BUY 2650\nSL 60\nTP1 2660\nTP2 2670",
    "sl_en_pips": "GOLD BUY 2650\nSL 60 pips\nTP1 2660\nTP2 2670",
    # Otros instrumentos
    "otro_par": "EURUSD SELL NOW\nEntry 1.0850\nSL 1.0890\nTP1 1.0810\nTP2 1.0780",
    "otro_etiqueta": "Par: GBPJPY\nCOMPRA\nEntrada: 191.20\nSL: 190.70\nTP1: 191.80",
    "otro_indice": "NAS100 BUY ZONE 20100 - 20080\nSL 20040\nTP1 20150",
    "otro_cripto": "BTC\nDirection: LONG\nEntry 64000\nSL 63000\nTP1 65000",
    # Avisos y señales a medias
    "aviso_zona": "Gold Sell Zone",
    "aviso_senal": "🟢 NUEVA SEÑAL DE COMPRA 🟢",
    "aviso_ahora": "XAUUSD SELL NOW",
    "a_medias_sin_tp": "GOLD BUY ZONE 2650 - 2646\nSL 2640",
    "a_medias_sin_sl": "GOLD SELL ZONE 2650 - 2654\nTP1 2645",
    # Seguimiento
    "tp_alcanzado": "HIT TP1 ✅ +40 pips",
    "tp_alcanzado_detras": "TP3 alcanzado, enhorabuena",
    "tp_alcanzado_marca": "GOLD TP2 ✅",
    # Mensajes sin operación
    "charla": "Buenos días, hoy hay datos de empleo a las 14:30",
    "charla_con_direccion": "I would not buy anything today, wait for the news",
    "sl_sin_direccion": "Mueve el SL a 2650",
    "vacio": "",
    "espacios": "  \n ",
    "nulo": None,
}
