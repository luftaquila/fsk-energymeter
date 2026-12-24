# Formula Student Korea Electric Energy Meter

<p align="center">
  <img src=".github/assets/main-housing.png" width="33%"><img src=".github/assets/wireless-housing.png" width="33%"><img src=".github/assets/controller-housing.png" width="33%">
</p>

For the previous version, see [v1](https://github.com/luftaquila/fsk-energymeter/tree/v1).

1. [Main module](#1-main-module)
2. [Wireless module](#2-wireless-module)
3. [Controller](#3-controller)
4. [Development](#4-development)
5. [DISCLAIMER](#5-disclaimer)
6. [LICENSE](#6-license)

## 1. Main module

<p align="center">
  <img src=".github/assets/main-housing.png" width="49%"><img src=".github/assets/main-pcb.png" width="49%">
</p>

* Data recording to Micro SD
  * 665 Hz HV bus voltage and current
  * 100 Hz LV supply voltage
  * 1 Hz MCU temperature
  * CAN 2.0 A/B, CAN FD (max. 5 Mbps)
  * Real-world time of each record
* Energy accumulation and violation check
* Data extraction via USB-C HS and Wi-Fi
* Web-based data viewer

### 1-1. Specifications

| | MIN | TYP | MAX | UNIT |
|:-:|:-:|:-:|:-:|:-:|
| Supply voltage | 4.5 | | 28 | V |
| HV bus voltage<sup>1</sup> | -80 | | 600 | V |
| HV bus voltage resolution | | 0.11 | | mV/LSB |
| HV bus current<sup>2</sup> | -400 | | 400 | A |
| HV bus current resolution | | 0.18 | | mA/LSB |
| Record interval | 1.467 | 1.504 | 1.583 | ms |

<sup>1</sup> 960 V full scale.\
<sup>2</sup> Nominal. ±1500 A full scale.

### 1-2. Connectors

| | LV | HV | HV current |
|:-:|:-:|:-:|:-:|
| Model | [Molex 5569-04A2 (39300040)](https://www.molex.com/en-us/products/part-detail/39300040) | [Molex 5569-02A2 (39300020)](https://www.molex.com/en-us/products/part-detail/39300020) | 2x [Amphenol RL9100-101-F1](https://www.amphenol-industrial.de/en/products/xev-connectors/radlok/male-receptacle-1-pole-rl9100101f1bk) |
| Image | <img src=".github/assets/lv.png" width="300"> | <img src=".github/assets/hv.png" width="300"> | <img src=".github/assets/radlok.png" width="300"> |
| Mate | [Molex 5557-04R (39012040)](https://www.molex.com/en-us/products/part-detail/39012040) | [Molex 5557-02R (39012020)](https://www.molex.com/en-us/products/part-detail/39012020) | [Amphenol RL01001 series](https://www.amphenol-industrial.de/en/products/xev-connectors/radlok) |

> [!CAUTION]
> The device has no CAN termination resistor. Terminate the bus outside the device.

> [!CAUTION]
> The pinout differs from v1. Misconnection of the pins may cause permanent damage to the device.

### 1-3. Usage

#### Record data

Power the device with LV or USB.

It automatically starts a new recording and saves the data every 100 ms.

The LEDs show the state of the device.

| | Green | Red |
|:-:|:-:|:-:|
| Off | Not recording | No error |
| Steady | Booting | Error present |
| 1 Hz blink | Extraction mode | Some data lost |
| 4 Hz blink | Recording | Rule violation detected |

#### Extract data over USB

Connect the USB-C port of the device to a PC.

The device stops recording and appears as a read-only USB drive with the log files.

Power-cycle the device to start a new recording.

#### Extract data over Wi-Fi

The access point opens when the HV bus stays below 20 V for 5 seconds.

1. Connect to `fsk-energymeter-<device ID>` with the Wi-Fi password of the device.
2. Open [192.168.4.1](http://192.168.4.1) and start the extraction.
    * The device stops recording and lists the log files.
3. Download the log files, then resume recording.
    * Recording resumes when the HV bus rises above 20 V.

#### Configure the device

In extraction mode, administrators can do the following over USB-C or Wi-Fi.

* Change settings
* Store calibration values
* Format the Micro SD card
* Update the firmware

The clock syncs automatically with the PC or phone during the extraction.

#### View data

Open the log file in the viewer to see graphs, statistics, and rule check results.

The viewer is a single HTML file that also works offline.

> [!NOTE]
> The v1 logs can be opened only in the v1 viewer.

### 1-4. DIY

#### Bill of materials

<details>
<summary>Parts list</summary>

| Part | Model | Quantity |
|:-:|:-:|:-:|
| LV connector | [Molex 5569-04A2 (39300040)](https://www.molex.com/en-us/products/part-detail/39300040) | 1 |
| HV connector | [Molex 5569-02A2 (39300020)](https://www.molex.com/en-us/products/part-detail/39300020) | 1 |
| HV current connector | [Amphenol RL9100-101-F1](https://www.amphenol-industrial.de/en/products/xev-connectors/radlok/male-receptacle-1-pole-rl9100101f1bk) | 2 |
| Shunt | [Vishay WSBS8536L0250JK20](https://www.vishay.com/docs/30397/wsbs8536-20.pdf) | 1 |
| CR927 socket | [MY-927-01](https://www.lcsc.com/product-detail/C964850.html) | 1 |
| Washer | Nord-Lock NL10 | 2 pairs |
| Nut | M10 | 2 |
| Bolt | M2.5 * 8mm | 3 |
| Bolt | M3 * 5mm | 1 |
| Bolt | M3 * 12mm | 4 |
| Bolt | M3 * 25mm | 2 |
| Bolt | M4 * 10mm | 8 |
| Heat-set insert | M3 * 3 * 5mm | 1 |
| Heat-set insert | M3 * 5 * 5mm | 6 |
| Heat-set insert | M4 * 5 * 6mm | 8 |
| LED light guide | Ø3 * 18mm PMMA rod | 2 |
| Battery | CR927 | 1 |
| Micro SD card | FAT32 | 1 |

</details>

#### Build hardware

1. Download `fsk-energymeter-pcb.zip` from the [latest release](https://github.com/luftaquila/fsk-energymeter/releases/latest) and extract it.
2. Place a JLCPCB PCBA (SMT) order using the GERBER, BOM and CPL files at the *main/gerbers/* directory.
3. Solder following parts manually after the PCB arrives.
    * Molex 5569-04A2 LV connector
    * Molex 5569-02A2 HV connector
    * MY-927-01 CR927 socket
4. Insert the CR927 battery and the Micro SD card into the meter PCB.

#### Final assembly

1. Download `fsk-energymeter-3d.zip` from the [latest release](https://github.com/luftaquila/fsk-energymeter/releases/latest) and extract it.
2. 3d-print `main-tray.stl`, `main-panel.stl`, `main-cover.stl` and `main-jig.stl`.
3. Install the heat-set inserts.
4. Fasten the RADLOK receptacles to the panel.
5. Fasten the shunt to the RADLOK studs with the NL10 washers and M10 nuts.
6. Fasten the PCB to the jig with the M2.5 bolts.
7. Insert the shunt sense pins into `J6`, and fasten the panel to the jig with three M3 * 12mm bolts.
8. Turn the jig over and solder the sense pins.
9. Move the soldered assembly from the jig to the tray, and fasten the PCB, panel and cover.
10. Insert the PMMA rods into the cover.

#### Upload firmware

1. Unscrew and remove the cover.
2. Connect a USB cable to the `D-`, `D+`, `5V` and `⏚` holes of the device.
3. Hold `BT` low and pull `EN` low briefly to enter the download mode.
4. Flash the firmware over USB.

## 2. Wireless module

<p align="center">
  <img src=".github/assets/wireless-housing.png" width="49%"><img src=".github/assets/wireless-pcb.png" width="49%">
</p>

* Live telemetry over LoRa
  * GPS position and speed
  * HV bus voltage and current
  * Discharged and regenerated energy
  * Rule violation status
  * Emergency stop status
  * Recording and communication status
* Remote emergency stop

### 2-1. Specifications

| | MIN | TYP | MAX | UNIT |
|:-:|:-:|:-:|:-:|:-:|
| `KILL` output voltage | 0 | | 30 | V |
| LoRa frequency | | 923.3 | | MHz |
| LoRa bandwidth | | 250 | | kHz |
| LoRa transmit power (EIRP) | | | 25 | mW |
| Telemetry interval | | 3.1 | | s |

### 2-2. Connectors

| | M12 |
|:-:|:-:|
| Model | [Amphenol LTW MSAS-05PMMR-SF7003](https://amphenolltw.com/product-info/M-Series/M-Series.M12.ACode/MSAS-05PMMR-SF7003.html)<br>(or [M12A-05PMMR-SF7003](https://amphenolltw.com/product-info/M-Series/M-Series.M12.ACode/M12A-05PMMR-SF7003.html)) |
| Image | <img src=".github/assets/m12.png" width="300"> |

`KILL` is an open-collector output for the vehicle shutdown circuit, pulled to `GND` during a stop.

> [!CAUTION]
> The wireless module has no CAN termination resistor. Terminate the bus outside the module.

### 2-3. Usage

#### Live telemetry

The wireless module sends the telemetry to the pit every 3.1 s.

#### Remote emergency stop

The team can stop the vehicle with the controller.

Once the command is authenticated, `KILL` turns on and stays on until every stop is released.

### 2-4. DIY

#### Bill of materials

<details>
<summary>Parts list</summary>

| Part | Model | Quantity |
|:-:|:-:|:-:|
| M12 connector | [Amphenol LTW MSAS-05PMMR-SF7003](https://amphenolltw.com/product-info/M-Series/M-Series.M12.ACode/MSAS-05PMMR-SF7003.html)<br>(or [M12A-05PMMR-SF7003](https://amphenolltw.com/product-info/M-Series/M-Series.M12.ACode/M12A-05PMMR-SF7003.html)) | 1 |
| GPS antenna | 25 * 25 * 4mm active patch, U.FL | 1 |
| LoRa antenna | 915 MHz band, SMA male | 1 |
| Antenna cable | U.FL to SMA female (waterproof) | 1 |
| Bolt | M2 * 5mm | 11 |
| Heat-set insert | M2 * 3 * 3.5mm | 11 |
| Heat-set insert | M3 * 5 * 5mm | 4 |
| Lid seal | Ø1 * 225mm silicone cord | 1 |
| Supercapacitor | [Eaton KR-5R5V334-R](https://www.eaton.com/content/dam/eaton/products/electronic-components/resources/data-sheet/eaton-kr-supercapacitors-coin-cells-data-sheet.pdf) (optional) | 1 |

</details>

#### Build hardware

1. Download `fsk-energymeter-pcb.zip` from the [latest release](https://github.com/luftaquila/fsk-energymeter/releases/latest) and extract it.
2. Place a JLCPCB PCBA (SMT) order using the GERBER, BOM and CPL files at the *wireless/gerbers/* directory.
3. Solder following parts manually after the PCB arrives.
    * Amphenol LTW MSAS-05PMMR-SF7003 or M12A-05PMMR-SF7003 M12 connector
    * Eaton KR-5R5V334-R supercapacitor (optional)

#### Final assembly

1. Download `fsk-energymeter-3d.zip` from the [latest release](https://github.com/luftaquila/fsk-energymeter/releases/latest) and extract it.
2. 3d-print `wireless-tray.stl` and `wireless-lid.stl`.
3. Install the heat-set inserts.
4. Fasten the PCB and the M12 connector to the tray.
5. Connect the GPS antenna to `GPS` of the PCB, and insert it into the tray groove.
6. Connect the antenna cable to `LoRa` of the PCB, and fasten its SMA connector to the tray.
7. Insert the silicone cord into the lid groove, and fasten the lid.
8. Connect the LoRa antenna.

#### Upload firmware

1. Unscrew and remove the lid.
2. Connect a USB cable to the `D-`, `D+`, `5V` and `⏚` holes of the wireless module.
3. Hold `BT` low and pull `EN` low briefly to enter the download mode.
4. Flash the firmware over USB.

## 3. Controller

<p align="center">
  <img src=".github/assets/controller-housing.png" width="49%"><img src=".github/assets/controller-pcb.png" width="49%">
</p>

* Remote emergency stop
* Live telemetry reception over LoRa
* Powered by an 18650 cell or USB-C

### 3-1. Specifications

| | MIN | TYP | MAX | UNIT |
|:-:|:-:|:-:|:-:|:-:|
| LoRa frequency | | 923.3 | | MHz |
| LoRa bandwidth | | 250 | | kHz |
| LoRa transmit power (EIRP) | | | 25 | mW |

### 3-2. Usage

#### Remote emergency stop

1. Turn on the power switch.
2. Press the emergency stop button to stop the vehicles.
3. Release the button to cancel the stop.

The LEDs show the state of the controller.

| | Green | Red |
|:-:|:-:|:-:|
| Off | Power off | No stop |
| Steady | Receiving telemetry | Stop confirmed |
| 1 Hz blink | No telemetry | Cancel not confirmed |
| 4 Hz blink | Low battery | Stop not confirmed |

> [!CAUTION]
> The controller can stop only vehicles in radio range with telemetry received.

#### Live telemetry

When the USB-C port is connected to a PC, the controller sends the received telemetry to the PC.

> [!NOTE]
> The 18650 cell is not charged over USB.

### 3-3. DIY

#### Bill of materials

<details>
<summary>Parts list</summary>

| Part | Model | Quantity |
|:-:|:-:|:-:|
| Emergency stop button | LAY37 or LA155, 22mm, NC contact | 1 |
| Power switch | MTS-102 toggle switch | 1 |
| Battery holder | 1S 18650 holder, 75 * 21.5 * 20.5mm | 1 |
| LoRa antenna | 915 MHz band, SMA male | 1 |
| Antenna cable | U.FL to SMA female, 100mm | 1 |
| Bolt | M2.5 * 8mm | 3 |
| Bolt | M3 * 8mm | 4 |
| Bolt | M2.5 * 6mm countersunk (or double-sided tape) | 1 |
| LED light guide | Ø3 * 17mm PMMA rod | 2 |
| Battery | 18650 | 1 |

</details>

#### Build hardware

1. Download `fsk-energymeter-pcb.zip` from the [latest release](https://github.com/luftaquila/fsk-energymeter/releases/latest) and extract it.
2. Place a JLCPCB PCBA (SMT) order using the GERBER, BOM and CPL files at the *controller/gerbers/* directory.
3. Solder the wires of following parts manually after the PCB arrives.
    * Battery holder to `BATTERY`, red to `+` and black to `-`
    * Power switch to `POWER`
    * NC contact of the emergency stop button to `E-STOP`

#### Final assembly

1. Download `fsk-energymeter-3d.zip` from the [latest release](https://github.com/luftaquila/fsk-energymeter/releases/latest) and extract it.
2. 3d-print `controller-tray.stl` and `controller-lid.stl`.
3. Fasten the power switch and the battery holder to the tray.
4. Fasten the PCB to the tray with the M2.5 * 8mm bolts.
5. Fasten the emergency stop button and the SMA connector of the antenna cable to the lid.
6. Connect the antenna cable to `LoRa` of the PCB.
7. Insert the PMMA rods into the lid.
8. Insert the 18650 cell, and fasten the lid with the M3 bolts.
9. Connect the LoRa antenna.

#### Upload firmware

1. Unscrew and remove the lid.
2. Connect the USB-C port of the controller to a PC.
3. Hold `BT` low and pull `EN` low briefly to enter the download mode.
4. Flash the firmware over USB.

## 4. Development

> [!NOTE]
> This section is *NOT REQUIRED* in general, and is for developers.

<details>
<summary>click to expand</summary>

### 4-1. Clone the repository

```sh
git clone https://github.com/luftaquila/fsk-energymeter.git --recursive
cd fsk-energymeter
```

### 4-2. Hardware

The PCBs are KiCad 10 projects.

* `device/main/hardware` meter PCB
* `device/wireless/hardware` wireless module PCB
* `device/controller/hardware` controller PCB
* `device/common/hardware` shared libraries

### 4-3. Housing

#### Prerequisites

1. [uv](https://docs.astral.sh/uv/)
2. KiCad 10 and [Node.js](https://nodejs.org/en/download/package-manager), for the assembly STEP and the 3D viewer page

#### Build

Set `DEVICE` to `main`, `wireless` or `controller`.

```sh
DEVICE=main
uv run --python 3.12 device/$DEVICE/3d/housing.py    # STL
uv run --python 3.12 device/$DEVICE/3d/assembly.py   # assembly STEP
uv run --python 3.12 device/$DEVICE/3d/validate.py   # check
sh device/common/3d/viewer/build.sh $DEVICE          # 3D viewer page
```

The main module and the wireless module have additional parts.

```sh
uv run --python 3.12 device/main/3d/jig.py          # soldering jig STL
uv run --python 3.12 device/wireless/3d/mounts.py   # vehicle mount STL
```

### 4-4. Log viewer

#### Prerequisites

1. [Node.js](https://nodejs.org/en/download/package-manager) >= v20
2. Install dependencies
    ```sh
    cd viewer
    npm install
    ```

#### Build and run

```sh
npm run dev          # development server at http://localhost:9800
npm run build        # production build for Docker image
npm run build:dev    # production build with no base url
npm run build:single # single file html build
```

</details>

## 5. DISCLAIMER

> [!IMPORTANT]
> 차량기술규정 및 출력제한 위반 여부는 대회장에서 제공하는 공식 에너지미터로만 판단합니다.\
> 비공식 에너지미터는 차량 제작 시 참고용으로만 사용해야 하며, 대회 중에는 사용할 수 없습니다.

## 6. LICENSE

For non-commercial use only:

```
"THE BEERWARE LICENSE" (Revision 42):
LUFT-AQUILA wrote this project. As long as you retain this notice,
you can do whatever you want with this stuff. If we meet someday,
and you think this stuff is worth it, you can buy me a beer in return.
```

이 저장소의 모든 내용물은 비상업적 용도에 한해 얼마든지 자유롭게 사용할 수 있습니다.\
이 프로젝트가 마음에 든다면, 언젠가 우리가 만나게 되었을 때 맥주 한 잔 사 주세요.
