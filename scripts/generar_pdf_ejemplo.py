"""
Genera un PDF de ejemplo sobre la visa de estudiante para Canadá, con 6
secciones bien delimitadas, para probar el sistema de punta a punta sin
necesidad de subir un documento real.

Uso:  python scripts/generar_pdf_ejemplo.py
Crea: pdfs/visa_canada.pdf
"""

from pathlib import Path

from fpdf import FPDF

SECCIONES = [
    (
        "1. Que es el permiso de estudios canadiense",
        "El permiso de estudios (study permit) es el documento oficial que emite el gobierno de "
        "Canada para autorizar a un extranjero a cursar estudios en una institucion de aprendizaje "
        "designada, conocida como DLI por sus siglas en ingles. No es lo mismo que la visa de "
        "residente temporal: el permiso autoriza a estudiar, mientras que la visa o la eTA autoriza "
        "a entrar al pais. La mayoria de los estudiantes latinoamericanos necesita ambos documentos. "
        "El permiso de estudios se solicita en linea a traves del portal de IRCC, el departamento de "
        "inmigracion canadiense. La duracion del permiso normalmente cubre todo el programa de "
        "estudios mas noventa dias adicionales, que sirven para preparar la salida del pais o "
        "solicitar una extension. Estudiar sin permiso valido puede generar una prohibicion de "
        "entrada futura, por lo que mantener el estatus vigente es responsabilidad del estudiante "
        "durante toda su estadia en Canada.",
    ),
    (
        "2. Requisitos academicos y carta de aceptacion",
        "El primer requisito es contar con una carta de aceptacion de una institucion de aprendizaje "
        "designada. Esta carta debe incluir el nombre completo del estudiante, el programa, la fecha "
        "de inicio, la duracion y el costo de la matricula. Las instituciones publicas y muchas "
        "privadas aparecen en la lista oficial de DLI del gobierno canadiense, y es fundamental "
        "verificar que el numero DLI de la institucion este vigente antes de pagar cualquier deposito. "
        "Ademas, desde 2024 la mayoria de los solicitantes necesita una carta de aval provincial o "
        "territorial, conocida como PAL o TAL, que confirma que la provincia reserva un cupo para el "
        "estudiante dentro de su limite anual. Algunos programas de posgrado y los estudiantes de "
        "primaria y secundaria estan exentos de este requisito. Los estudiantes deben ademas demostrar "
        "que cumplen el nivel de idioma exigido por la institucion, generalmente con examenes como "
        "IELTS, TOEFL o pruebas equivalentes en frances.",
    ),
    (
        "3. Solvencia economica y prueba de fondos",
        "El gobierno canadiense exige demostrar fondos suficientes para pagar la matricula del primer "
        "ano, los gastos de manutencion y el transporte de regreso. Desde 2024 el monto minimo de "
        "manutencion para un solicitante individual fuera de Quebec es de veinte mil seiscientos "
        "treinta y cinco dolares canadienses, adicional a la matricula, y este monto se actualiza cada "
        "ano. Las pruebas aceptadas incluyen estados de cuenta bancarios de los ultimos cuatro meses, "
        "certificados de inversion garantizada conocidos como GIC, cartas de credito educativo emitidas "
        "por bancos, becas oficiales y cartas de patrocinio familiar acompanadas de documentos que "
        "demuestren el origen de los fondos. Los oficiales de inmigracion revisan no solo el monto sino "
        "la trazabilidad del dinero: depositos grandes y recientes sin explicacion suelen generar "
        "rechazos. Una estrategia comun para paises latinoamericanos es abrir un GIC con un banco "
        "canadiense participante, lo que ademas agiliza el tramite en la via rapida de estudios cuando "
        "esta disponible.",
    ),
    (
        "4. Proceso de solicitud paso a paso",
        "La solicitud se presenta en linea creando una cuenta en el portal de IRCC. El sistema genera "
        "una lista de documentos personalizada segun la nacionalidad y el pais de residencia del "
        "solicitante. Los pasos tipicos son: obtener la carta de aceptacion y la carta provincial, "
        "reunir las pruebas financieras, completar los formularios en linea, pagar la tarifa de "
        "solicitud de ciento cincuenta dolares canadienses y la tarifa biometrica de ochenta y cinco "
        "dolares, y acudir a la cita de datos biometricos en el centro de solicitud de visas mas "
        "cercano. Segun el pais, puede requerirse un examen medico con un medico autorizado por IRCC "
        "y un certificado de antecedentes penales. Los tiempos de procesamiento varian entre cuatro y "
        "dieciseis semanas segun la temporada y el pais. Es recomendable aplicar al menos cuatro meses "
        "antes del inicio de clases y revisar la cuenta de IRCC con frecuencia, porque las solicitudes "
        "de documentos adicionales tienen plazos cortos de respuesta.",
    ),
    (
        "5. Carta de intencion y errores frecuentes",
        "La carta de intencion, tambien llamada carta explicativa o statement of purpose, es uno de los "
        "documentos mas decisivos y menos trabajados por los solicitantes. En ella el estudiante explica "
        "por que eligio ese programa y esa institucion, como se conecta con sus estudios o experiencia "
        "previa, como financiara su estadia y que vinculos mantiene con su pais de origen que garanticen "
        "su regreso. Los motivos de rechazo mas frecuentes para solicitantes latinoamericanos son: fondos "
        "insuficientes o sin trazabilidad, proposito de estudio poco convincente, historial academico sin "
        "relacion con el programa elegido, y dudas del oficial sobre la intencion de regresar al pais de "
        "origen. Un rechazo no impide volver a aplicar, pero la nueva solicitud debe responder "
        "directamente a los motivos del rechazo anterior, que se pueden conocer pidiendo las notas del "
        "oficial mediante una solicitud de acceso a la informacion.",
    ),
    (
        "6. Trabajo durante los estudios y permiso posgraduacion",
        "El permiso de estudios permite trabajar hasta veinticuatro horas semanales fuera del campus "
        "durante los periodos academicos y a tiempo completo durante las vacaciones programadas, siempre "
        "que el programa sea elegible y el estudiante mantenga matricula a tiempo completo. El conyuge o "
        "pareja de hecho puede acceder a un permiso de trabajo abierto en ciertos programas de maestria, "
        "doctorado y carreras profesionales especificas. Al terminar los estudios, el permiso de trabajo "
        "posgraduacion conocido como PGWP permite trabajar en Canada hasta tres anos segun la duracion "
        "del programa y el nivel educativo, y es una de las rutas mas solidas hacia la residencia "
        "permanente a traves de programas como Express Entry y los programas provinciales. Para ser "
        "elegible al PGWP el programa debe cumplir requisitos de duracion y de area de estudio, por lo "
        "que conviene verificar la elegibilidad antes de matricularse y no despues de graduarse.",
    ),
]


def main() -> None:
    destino = Path(__file__).resolve().parent.parent / "pdfs" / "visa_canada.pdf"
    destino.parent.mkdir(parents=True, exist_ok=True)

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.multi_cell(0, 9, "Guia de visa de estudiante para Canada\nSLVERA Education Advisor")
    pdf.ln(4)

    for titulo, cuerpo in SECCIONES:
        pdf.set_font("Helvetica", "B", 13)
        pdf.multi_cell(0, 8, titulo)
        pdf.ln(1)
        pdf.set_font("Helvetica", "", 11)
        pdf.multi_cell(0, 6, cuerpo)
        pdf.ln(4)

    pdf.output(str(destino))
    print(f"PDF de ejemplo creado: {destino}")


if __name__ == "__main__":
    main()
