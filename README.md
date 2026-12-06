# Trimmea

![Version](https://img.shields.io/github/v/release/guillermoyacob/trimmea?label=version&color=blue) ![Latest Downloads](https://img.shields.io/github/downloads/guillermoyacob/trimmea/latest/total?label=latest%20downloads&color=orange) ![Total Downloads](https://img.shields.io/github/downloads/guillermoyacob/trimmea/total?label=total%20downloads&color=brightgreen)

## English

Trimmea is a lightweight and portable audio editor for Windows. It allows you to play audio files, trim sections, adjust volume, apply fade-in and fade-out effects, and export the result in different formats.

It is built with Python and CustomTkinter, providing a simple graphical interface for basic audio editing.

### Screenshots

![Trimmea - Main interface](assets/main-interface.png)

### Features

- **Audio playback:** Open, play, pause, stop, and seek through audio files.
- **Audio trimming:** Set the start and end points to select the desired section.
- **Volume adjustment:** Adjust the output volume from 0% to 200%.
- **Fade effects:** Apply fade-in and fade-out effects.
- **Multiple input formats:** MP3, WAV, M4A, OGG, Opus, FLAC and AIFF.
- **Multiple output formats:** Export audio as MP3, WAV, M4A, OGG, Opus, FLAC and AIFF.
- **Portable:** No installation required when using the packaged executable.

### Requirements

Trimmea requires `ffmpeg.exe` to handle media processing and conversion, which is **not included** in this repository or in the release.

1. Download `ffmpeg-master-latest-win64-gpl.zip` from the [BtbN FFmpeg Builds](https://github.com/BtbN/FFmpeg-Builds/releases) page (*be careful not to choose another file with a similar name*).
2. Extract the downloaded ZIP file.
3. Open the `bin` folder and copy `ffmpeg.exe`.
4. Place `ffmpeg.exe` in the same folder as `Trimmea.exe`.

The release zip file also includes a `README.txt` setup guide with these instructions.

### Download

Get the latest version from the [Releases](https://github.com/guillermoyacob/trimmea/releases) page.

### Development

These instructions are for running the source code and building Trimmea on Windows.

**1. Clone the repository**

```powershell
git clone https://github.com/guillermoyacob/trimmea.git
cd trimmea
```

**2. Create and activate a virtual environment**

```powershell
python -m venv .venv
.venv\Scripts\activate
```

**3. Install the dependencies**

```powershell
python -m pip install -r requirements.txt
```

**4. Set up FFmpeg**

Download FFmpeg and place `ffmpeg.exe` in the project root, alongside `main.py`.

**5. Run from source**

```powershell
python main.py
```

**6. Build the executable**

Install PyInstaller:

```powershell
python -m pip install pyinstaller
```

Build Trimmea:

```powershell
python -m PyInstaller --noconfirm --clean --noconsole --onefile --name "Trimmea" --icon="assets/logo.ico" --add-data "assets/logo.ico;assets" main.py
```

The executable will be created in the `dist` folder.

FFmpeg must be placed manually alongside the generated `Trimmea.exe`.

### Contributions

Trimmea is maintained independently. Suggestions and bug reports are welcome, but external code contributions and pull requests are not currently accepted.

### License

The Trimmea source code is licensed under the [MIT License](LICENSE).

The **Trimmea name and logo are not covered by the MIT License** and are reserved by the author.

---

## Español

Trimmea es un editor de audio ligero y portable para Windows. Permite reproducir archivos de audio, recortar secciones, ajustar el volumen, aplicar efectos de entrada y salida gradual, y exportar el resultado en diferentes formatos.

Está desarrollado con Python y CustomTkinter, y ofrece una interfaz gráfica sencilla para realizar ediciones básicas de audio.

### Capturas de pantalla

![Trimmea - Interfaz principal](assets/main-interface.png)

### Características

- **Reproducción de audio:** Abrí, reproducí, pausá, detené y buscá posiciones dentro de archivos de audio.
- **Recorte de audio:** Establecé los puntos de inicio y fin para seleccionar la sección deseada.
- **Ajuste de volumen:** Modificá el volumen de salida entre 0% y 200%.
- **Efectos de transición:** Aplicá efectos de entrada y salida gradual (Fade In / Fade Out).
- **Múltiples formatos de entrada:** MP3, WAV, M4A, OGG, Opus, FLAC y AIFF.
- **Múltiples formatos de salida:** Exportá audio en MP3, WAV, M4A, OGG, Opus, FLAC y AIFF.
- **Portable:** No necesita instalación al utilizar el ejecutable compilado.

### Requisitos

Trimmea requiere `ffmpeg.exe` para procesar archivos multimedia y realizar conversiones de formato. **FFmpeg no está incluido** en este repositorio ni en el lanzamiento.

1. Descargá `ffmpeg-master-latest-win64-gpl.zip` desde la página de [BtbN FFmpeg Builds](https://github.com/BtbN/FFmpeg-Builds/releases) (*tené cuidado de no elegir otro archivo con un nombre similar*).
2. Extraé el archivo ZIP descargado.
3. Abrí la carpeta `bin` y copiá `ffmpeg.exe`.
4. Colocá `ffmpeg.exe` en la misma carpeta que `Trimmea.exe`.

El archivo ZIP de la versión también incluye una guía de configuración `README.txt` con estas instrucciones.

### Descarga

Obtené la última versión desde la sección de [Releases](https://github.com/guillermoyacob/trimmea/releases).

### Desarrollo

Estas instrucciones sirven para ejecutar el código fuente y compilar Trimmea en Windows.

**1. Clonar el repositorio**

```powershell
git clone https://github.com/guillermoyacob/trimmea.git
cd trimmea
```

**2. Crear y activar un entorno virtual**

```powershell
python -m venv .venv
.venv\Scripts\activate
```

**3. Instalar las dependencias**

```powershell
python -m pip install -r requirements.txt
```

**4. Configurar FFmpeg**

Descargá FFmpeg y colocá `ffmpeg.exe` en la carpeta raíz del proyecto, junto a `main.py`.

**5. Ejecutar desde el código fuente**

```powershell
python main.py
```

**6. Compilar el ejecutable**

Instalá PyInstaller:

```powershell
python -m pip install pyinstaller
```

Compilá Trimmea:

```powershell
python -m PyInstaller --noconfirm --clean --noconsole --onefile --name "Trimmea" --icon="assets/logo.ico" --add-data "assets/logo.ico;assets" main.py
```

El ejecutable se creará en la carpeta `dist`.

FFmpeg debe colocarse manualmente junto al `Trimmea.exe` generado.

### Contribuciones

Trimmea es mantenido de forma independiente. Las sugerencias y los informes de errores son bienvenidos, pero actualmente no se aceptan contribuciones de código externas ni pull requests.

### Licencia

El código fuente de Trimmea está bajo la [Licencia MIT](LICENSE).

El **nombre y el logotipo de Trimmea no están cubiertos por la Licencia MIT** y están reservados por su autor.