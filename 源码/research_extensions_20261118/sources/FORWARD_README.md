# README
This is version 2 of the dataset, where the following changes has been made:
* Added extra explanations in `Data_variables.{csv,xlsx}`.
* Added clarifications in `README_code.md` in `analysis_code.zip` and updated the script file `datahandlers/data.py`.

### Dataset title:
FORWARD: Dataset of a forwarder operating in rough terrain

### Creators:
Mikael Lundbäck, Erik Wallin, Carola Häggström, Mattias Nyström, Andreas Grönlund, Mats Richardson, Petrus Jönsson, William Arnvik, Lucas Hedström, Arvid Fälldin and Martin Servin

### Responsible organization:
Umeå University

See the Researchdata.se catalogue entry for this dataset for complete metadata, including the dataset description, recommended citation, contact information, and information about how to obtain the dataset. 

### Description:
This is the FORWARD dataset, a high-resolution multimodal dataset of a cut-to-length forwarder operating in rough terrain on two harvest sites in the middle part of Sweden.

### License:
CC BY 4.0

Essential information for dataset use
----------------------------------------
The FORWARD dataset comprises detailed sensor and log data from a Komatsu cut-to-length forwarder, collected during operations in challenging terrain as well as on gravel roads at two Swedish harvest sites. Sensor instrumentation includes RTK-GNSS for precise positioning, a 360-camera for visual documentation, operator seat vibration sensors, CAN-bus signal logging, and multiple IMUs mounted on the machine. The dataset provides time-stamped vehicle positions with centimeter-level accuracy, and machine event logs sampled at 5 Hz, covering variables such as driving speed, fuel consumption, and crane activity. Additionally, high resolution terrain data from helicopter-borne laser scanning (1500 points/m²) is included, along with StanForD production log files containing detailed event records for each work session.

About 18 hours of regular wood extraction work during three days is annotated from 360-video material into individual work elements. We also include controlled experiments, both on forest roads and in terrain. Experiments are structured and presented in a number of scenarios. Scenarios include tests with and without steel tracks, different load weight, and different target driving speeds. The dataset is intended for developing models and algorithms for trafficability, perception, and autonomous control of forest machines using artificial intelligence, simulation, and experiments on physical test beds.

Note that all tests were conducted in a field setting with limited disruption of normal work, meaning that machine- and terrain data have the same level of noise as can be expected in production forestry. This also applies to what we call controlled experiments, altough repeated runs were done on the same road- and terrain circuits with different machine-configurations, it is not an artificial environment adapted purely for scientific purposes. Furthermore, the creation of the dataset was made possible through collaboration between universities and industry, meaning that the researcher do not have full control of all technical processes e.g. within the forwarder or the LiDAR-scanning helicopter, not least due to confidentiality reasons.

### Download instructions
The entire dataset is about 1 TB in total. Most users will not be interested in downloading the complete dataset since a large portion consists of 360-video and LiDAR las files. It is recommended to leave out video and las/laz files as a start and only download them if they are of specific interest. Furthermore, there are lightweight copies of the 360-video data that would be sufficient in many cases. Digital terrain models that are ready to use are provided as geotiff files, those are recommended if the user do not have specific interest in their generation. As a guide for downloading, a manifest of all files and their filesize is provided.  

### Software to read, analyse, and visualize the data
The data can be analysed using the provided analysis code (more information in the following section). The dataset contains compressed NumPy arrays `.npz`, which can be analysed using [NumPy](https://numpy.org/doc/stable/index.html) in [Python](https://www.python.org/). We refer to their respective websites for installation instructions.

The analysis scripts uses publically accessible packages written for Python. The required packages are listed in `requirements.txt`. Installing packages for Python is OS-dependent, so we refer to the [official documentation](https://packaging.python.org/en/latest/tutorials/installing-packages/) on how to install them. In short, for Unix/MacOS
```
python3 -m pip install -r requirements.txt
```
In windows
```
py -m pip install -r requirements.txt
```

The code is described by a separate `README.md`-file found in the zipped code folder. Windows users might have to change e.g. filepath conventions that differ between unix-like systems and windows. 

Dataset organization
--------------------
In the following file structure, we specify the union of folders found in the dataset from Björsjö and Märrviken. They have most data in common, but some measurements were done at one site and not another, so some folders exist in one site folder and not another. However, we collect it here to avoid repetition.

Note that all time series data have an absolute start and end time, which means that overlapping time regions between data indicates that they were measured at the same time. Other data (like LiDAR point clouds) simply represent a static image of the test site(s).

For an exhaustive list of variables, including units and some descriptions, we refer to `Data_variables.csv`. 

```
README.md (this file)
manifest.txt
analysis_code.zip
FORWARD_dataset 
	Data_variables.csv
	Data_variables.xlsx
	Scenario_timecodes_table.csv
	StanForD 2010-english-updated 2021.pdf
	timestamps_surface_material.yml
	timestamps_tracks_on.yml
	{2024_Bjorsjo,2023_Marrviken}/
		Geodata/
			Helicopter_LiDAR/
				Original and classified LiDAR data (las and laz-files). 
			Drone_camera/
				Orthographic image (geotif files) and photogrammetric point clouds (las-files).
		Imu_data/
			Data (csv files). 
			Syncronization timestamps (yml-files).
		Machine_signal_data/
			One single csv-file per experimental site.
		Photos/
			Photos taken at site during tests.
		Polycam_3d_scanned_objects/
			Subfolders with 3D scanned objects from Märrviken.
		StanForD_data/
			Standardized StanForD data files (fpr, hpr, and mom) recorded during test days.
		Video/
			Original-format video from gopro cameras (not 360) and mobile phones from Märrviken.
			regular_video/
				Original-format video from gopro cameras (not 360) and mobile phones from Björsjö.
			360_video/
				Original-format video from the 360 camera mounted on top of the forwarder, sorted by date.
				lightweight/
					Converted 360 video files with lower quality but better ease-of-use.
		Vibration_data/
			wav-files with vibration measurements.
			yml-file with synchronization timestamps. 
		Work_element_annotation/
			List of manually (from 360 video) annotated work elements during regular work.
```

Datafile descriptions
----------------------
We use wildcards `*` to denote "any text" in a filename. So `timestamps_*.yml` means a filename that starts with `timestamps_` and ends with `.yml`, with any text in-between. Note that the analysis code provided in this repository can parse all of the different datatypes, see code readme. Below we also specify alternative methods of parsing the data.

* `manifest.txt`
	* Textfile listing all files in the dataset and their filesize. Tab separated format (TSV).
* Imu-data `*.csv`-files
	* Contains measurements from the IMU units versus time (available for parts of the Björsjö data).
	* We use wit-motion WT901SDCL IMU:s from 2024 with memory card storage. 
	* The IMU:s are synchronized by inducing and subsequently identifying characteristic events (rotation about a single axis, brief free-fall) at known time instants at the start and end of measurements. The synchronization method achieve a temporal accuracy on the order of one second.
	* Angular speed in the Z-direction for IMU 1 to 8 (IMU 6 broke down) is wheel rotation, other variables are uncalibrated. IMU:s were mounted on the air filling vents of the wheels, with X pointing upwards with vent 9 o'clock on the left side and 3 o'clock on the right side.
	* Configuration on the machine:
	```
		 Front
		1      3 --> z
		2      4

		5      7
		-      8
		  Rear
	```
	* IMU:s 9 to 12 were mounted on the chassis boogie parts during 17th and 18th of September 2024 and on the articulated waist during the 19th, both times with the following configuration:
	```
	  	 Front
		9      10

		11     12
		  Rear
	```
	* Columns:
		* `Time` - Absolute time.
		* `Acc*` - Acceleration in x, y and z.
		* `As*` - Angular speed in x, y and z.
		* `Ang*` - Angle in x, y and z.
* `drivingCycleLogUmit*.csv`
	* Contains the measured variables provided by Komatsu Forest as described in `Data_variables.csv`, recorded as time series.
	* These files are quite large and can be difficult to open in e.g. Excel. We recommend using our analysis code to extract wanted regions, or to parse and extract parts of the data using e.g. Python.
	* The method for monitoring, processing and storing machine data is part of Komatsu Forest's proprietary system and partly confidential. The main features are described in the patent[^1].
* `Data_variables.csv/xlsx`
	* Descriptions of all time-series variables recorded by the forwarder and external sensors.
	* .csv and .xlsx version available for different user preferences.
	* Columns:
		* `Variable` - Variable name.
		* `Machine-internal sensor/data` - True if the variable was recorded within the log-routine provided by Komatsu Forest.
		* `Valid range` - Range of said measured variable.
		* `Unit` - Unit of said measured variable.
		* `Description` - Description of said measured variable.
* Video (`.mp4`, `.mov`, `.lrv`, and `.360`)
	* Within the 'video'-folders there are mp4, mov, lrv and 360 video files, of which the former three can be used in any video player (e.g. VLC Media Player) while 360 files need the designated GoPro player or some pre-processing. lrv are low-resolution video files of the original 360 file displayed as a double fisheye.
	* The video filenames are used in the analysis scripts for synchronization and identification and should be preserved, we recommend the examples in the code readme for navigation among the files. 
	* In the 'lightweight' folder under '/2024_Bjorsjo/Video/360_video/', stitched versions of the 360-videos of lower quality are stored. To preserve timestamps from the uncut versions relevant for the 'Work_element_annotation.xlsx', the unrelevant speech etc. between tests are masked by removing the sound from all stitched videos.
	* Some 360 video material are accidently recorded in the timelapse mode. Those parts are still included and were used for work element annotation.
	* For information about detailed technical specifications of the cameras used we refer to respective manufacturer. For capturing 360-video we used a GoPro Max from 2024 with two spherical lenses. For regular video we used GoPro Hero 12 Black cameras and Iphone and Android mobile phones.  
* Photos (`.jpg` and `.png`)
	* Photos taken of the site and the forwarder during the experiments, in compressed jpg-format or png.
	* All photos were captured with Iphone or Android mobile phones.
* `Work_element_annotation.xlsx`
	* Contains manual annotations of 360-video files in Swedish provided by Swedish University of Agricultural Sciences, available for parts of the Björsjö data, about 18 hours of regular work.
	* Each sheet correspond to one of the lightweight stitched videos mentioned above, the mapping is specified within the analysis scripts.
	* Columns:
		* `ORDER` - Sequential numbering of events.
		* `ID` - descriptive ID of the work.
		* `DESCRIPTION` - short description of the work.
		* `RATING` - Unknown and unused variable.
		* `START` - Start time of the event/work element, in seconds.
		* `END` - End time of the event/work element, in seconds.
		* `DURATION` - End time minus start time.
* `*.npz`
	* NumPy compressed array (npz) files is a compressed format that stores all of the data in the dataset synced in time, excluding video files. These can be opened using the `NumPy` package in Python.
	* Whenever a temporal subset or synchronized multisensor merge of the dataset is saved with the analysis scripts, the file format is npz.
* Polycam 3D objects (`.fbx`, `.stl`, `.glb`, `.mtl`, `.obj`, `.dae`)
	* Mobile phone videos of specific obstacles and log-piles were processed using [Polycam](https://poly.cam/), which can be opened using said software or various third-party alternatives depending on file type. 
	* We consider these files as extra, free for the user to explore and use, and have preserved all miscellaneous files produced by the software.
* `*.wav`
	* Vibrational data from the operator's seat, measured in the .wav (Waveform Audio) file format by Skogforsk and Swedish University of Agricultural Sciences. Available for parts of the Björsjö data.
	* We recommend following our examples in the code readme to parse these files, they can also be read as bitstreams using e.g. the package `SciPy` in Python. This gives you the sample rate of the data, as well as the data over time.
	* A Svantek 106D instrument with SV 38V accelerometer was used (in the operator's seat).
	* Channel 0, 1, and 2 contain data from the measurements while channel 3, 4, and 5 were automatically stored but remain empty.
* StanForD (`.fpr`, `.hpr`, and `.mom`)
	* Some of the data stored according to the StanForD standard. Basic background and some specifications can be found in the file `StanForD 2010-english-updated 2021.pdf`, for more information please look online, e.g. (https://www.skogforsk.se/english/projects/stanford/stanford-2010/).
	* File types included are .fpr, .hpr, and .mom files. Forwarder data in this format is not available for the Märrviken site.
	* The provided analysis code can parse these files. If this code is not used, we refer to the StanForD manual for more information on how to correctly parse this data.
* `*.la[s,z]`
	* LiDAR pointclouds (helicopter) as well as photogrammetric pointclouds (drone) in the LAS file format, uncompressed or compressed.
	* Pointclouds can be parsed by many programmes, e.g. PDAL, CloudCompare and QGIS.
	* A Riegl Vux 120 LiDAR sensor[^2] was used, recording laser pulses in the near-infrared spectrum (1064 nm). 
	* The target flight height for the LiDAR-scan was 150 meters according to SCA forest company who ordered the scans.
	* Resulting point cloud densities is about 500 to 2500 points/m². 
	* Flight height of the drone is 60 m and 50 m for Märrviken and Björsjö respectively, with 80% overlapp in both directions. The orthomosaic and photogrammetric point cloud was produced by SCA forest company, that also performed the flight.
	* The photogrammetric point clouds for both sites are tiled into files corresponding to one hectare area each. A CSV-file including the tile filenames and their extent is provided in respective folder for easy visualization in for example QGIS.
* `*.tif`
	* GeoTIFF files of terrain models generated from the LiDAR `.la[s,z]` files.
	* The terrain models were calculated using the `ground-classification` code files found in the appended `analysis_code.zip` file. Cloth Simulation Filtering (CSF) was used to create the final  Digital Terrain Model (DTM) with modified parameters to include boulders and obstacles. See the README supplied within `analysis_code.zip` for more information.
	* GeoTIFF files can be parsed by many programmes, e.g. GDAL and QGIS.
* `timestamps_*.yml` and `*_sync_times.yml`
	* These `YAML`-files have a list of time codes in `YAML`-format that specifies, e.g., which ground condition was tested (`timestamps_surface_material.yml`) during a window of time.
	* `YAML`-files can be opened with any text editor.
* `*_log_in_Swedish.txt`
	* Notes from the field in Swedish. These notes contain information such as which mode the machine was running at, what was done in-between tests, etc.
	* Created in Emacs and not tested with MS Word.
* `Scenario_timecodes_table.csv`
	* Information from field notes that have been formalized into specific scenarios and named according to our naming convention. These scenarios are easily extracted from the dataset and can be used for various purposes, e.g. for training of tratrafficability models.
	* Columns:
		* `scenario` - A string description of the scenario tested. This uses a specific naming convention:
			* Positional arguments for "location" and "surface-material", 3 letter location code and one-word surface-material description.
			* Keyword arguments for systematically varied parameters.
			* Pairs of one-words, separated by underscore: `description_value`.
			* Order principle; parameters which are more seldom varied are placed first.
			* Free text descriptions, separated by dash, where multiple words are combined with underscore.
		* `location` - Location of the scenario test, Märrviken (MRV) or Björsjö (BRJ).
		* `timecode` - A timecode {start time, duration} of said scenario.
		* `load` - Amount of load on the forwarder.
		* `tracks` - If steel tracks were used or not.
		* `material` - surface material during the test.
		* `gear` - If the forwarder was in reverse gear.
* `*.txt` and `*.pdf`
	* Documentation either in plaintext (`.txt`) or in Portable Document Format (`.pdf`).
	* The plaintext files can be opened using any text editor. PDFs are easily read with PDF-viewers, like `evince` and Adobe PDF Reader.

### Notes

Reference information
---------------------
### Abbreviations:
* MRV - Märrviken
* BRJ - Björsjö
* hpr - Harvester production data
* fpr - Forwarder production data
* mom - General machine data
* imu - Inertial Measurement Unit

### Version control:
The code files are a static copy of code under version control which cannot be accessed publically. However, the code is tailor-made for the stored data and unless it changes, the scripts do not need modification.

### Source code information:
The analysis code was tested with Python v3.11.13. The packages and the versions used are listed in the `requirements.txt`-file, see the installation instruction above.

### Data Quality:
* GNSS-variables from the machine data, such as positions, heading, and speed are captured with a system developed by Komatsu Forest that use two RTK-GNSS recievers on the cabin roof. When internet connection is available (most of the time) the system is connected to the Swedish SWEPOS network of base stations, enabling centimeter-level accuracy for positions. The dual reciever setup enable computation of heading. The accuracy variable value 'RTK_Fix' in the dataset indicate optimal accuracy for the position and heading respectively.
* The video files are cut or muted to remove conversations held between tests.
* For pointcloud data, generated digital terrain models, and plotted machine paths, the coordinate reference system SWEREF99 - TM (EPSG:3006) is used. The experimental sites are situated relatively close to Sweden's central meridiane, mitigating east-west related distortions. 
* Drone orthomosaics from the Märrviken site have been manually corrected in X and Y direction by aligning visible objects with the terrain models produced from helicopter-borne LiDAR. This was necessary since the drone used 2023 did not have any positional correction available and no manual control points were arranged in the field. The level of accuracy is sufficient for using the orthomosaic for visualization purposes together with the LiDAR data, for other uses it may be insufficient.

### References:
[^1]: Tjernberg F. Work machine and method for monitoring a control system at a work machine. U.S. Patent No 11,601,454, 2023.

[^2]: RIEGL Laser Measurement Systems GmbH. Horn, Austria. Riegl Vux 120 online datasheet accessed 2025-12-12: https://www.gtbi.net/wp-content/uploads/2021/06/riegl-vux-120_folleto(EN).pdf
