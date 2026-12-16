# WheresMyWater

WheresMyWater is a tool designed in Python to generate stream networks and Planet imagery as they pertain to watersheds. The tool was designed for use in the Yukon but could easily be adapted for any other region using a projected coordinate system.  
The code in its totality is constituted of four main components:  
1.	AOI definition and watershed selection  
2.	DEM mosaicking and clipping  
3.	Hydrological analysis  
4.	Planet satellite imagery  
The combination of these four components will output a complete batch of files containing all the information pertinent to the AOI.  
The entire program is run with a configuration file, which allows the user to customize all in-code variables, (AOI, chosen datasets, hydrological parameters, satellite imagery parameters, API key, etc).  
The final outputs are automatically filed into separate directories for watershed, hydrological, and satellite imagery data.  


## Requirements and Dependencies
Your computer must have Python, as well as many packages as follows:  
Python libraries  
| Library          |Application                                               |
|------------------|----------------------------------------------------------|
|planet            |Planet API authentication, imagery searching and ordering |
|geopandas         |Manipulating vector data                                  |
|shapely           |Manipulating vector data                                  |
|rasterio          |Reading, mosaicking, clipping, and writing raster datasets|
|GDAL (osgeo)      |Raster translation, reprojection, and image processing    |
|whitebox-workflows|Hydrological and terrain analysis                         |
|whitebox          |Additional Whitebox geospatial processing tools           |
|asyncio           |Asynchronous Planet API operations                        |
|threading         |Manages asynchronous operations in an event loop          |
|numpy             |Numerical processing                                      |
|json              |Manipulating JSON files                                   |
|datetime          |Managing dates and timestamps                             |
|pathlib           |File path management                                      |
|os                |Interacts with operating system directly                  |
|sys               |Interacts with python interpreter and runtime             |
|argparse          |Parsing and writing arguments for the command line        |
|configparser      |Reads and manages configuration file & interactions       |
|getpass           |Secure API key insertion                                  |	
|glob              |Finds files using wildcard searches                       |


## Installation
The program is best run within a dedicated Python environment.  
For example, using Conda:  

```
conda create -n wheresmywater python=3.11  
conda activate wheresmywater  
conda install -c conda-forge gdal geopandas rasterio shapely  
pip install planet whitebox whitebox-workflows  
```

## What the user must have ready
1. **Area of Interest (AOI)**    
The AOI is made as a box using the shapely package, with coordinates defined in the configuration file by the user. The main use of the AOI is to identify watersheds that intersect it.The user should be ready to input the coordinates of this bounding box.    
The default CRS (projection) is: EPSG:3578  

2. **Watersheds**    
Watershed files must be GeoPackage (.gpkg) files. The user must already have these files.    
All GeoPackage files must:  
a) Contain valid geometries, and    
b) Have a defined coordinate reference system (be projected).  
The code will automatically identify watersheds in the directory which intersect the AOI.  

3. **Digital Elevation Models (DEMs)**    
The hydrological analysis component requires elevation data in GeoTIFF (.tif) format.   
This code can enact two methods of DEM selection:  
a) Mosaicking multiple DEM tiles  
This means the intersecting DEM tiles will be selected and mosaicked for hydrological processing.  
a) Choosing a pre-made DEM   
A path to an existing DEM can be specified by the user in lieu of the first workflow.  

4. **Planet satellite imagery**    
The Planet imagery component requires an active planet account, a valid Planet API key, valid acquisition dates, and the pre-defined AOI.  
The Planet API key is entered securely through a password-style prompt when the imagery component runs.  

## Configuration File  
WheresMyWater uses a configuration file (.cfg) to accept all user-defined data.  
### Input  
The program is configured to use an existing WorldDEM Neo Digital Terrain Model (DTM).  
[Input]  
dem_file = WorldDEMNeo_DTM_015_N63_50_W135_50_DEM.tif  
dem_tiles_directory =  
1. dem_file: Specifies the existing DEM raster.  
2. dem_tiles_directory: Left blank if an existing DEM is being supplied to the code, rather than multiple tiles being mosaicked.  

### Area of Interest
The user defines xmin, xmax, ymin, and ymax, as well as the CRS.  
```
[AOI]  
xmin = int or float  
ymin = int or float   
xmax = int or float  
ymax = int or float  
crs = EPSG:3578 (default, can be changed for use in different areas)
```
### Watershed Inputs  
```
[Watershed]  
input_directory: The working directory containing watershed GeoPackage files.  
output_directory: The directory where watershed features intersecting the AOI are saved.
``` 
### Hydrological Processing
```
[Hydro]
flow_accum_threshold = int or float
```
The flow accumulation threshold determines which raster cells will classify as streams. A low threshold may cause an abnormal appearance with way too streams which will have a straight and linear appearance.  
Note: Hydrological processing is currently disabled, but this parameter is retained for future analysis.  
### PlanetScope Imagery
```
[Planet]  
start_date = date (YYYY-MM-DD)  
end_date = date (YYYY-MM-DD)  
max_cloud_cover = int or float  
max_view_angle = int or float (optional)  
sun_azimuth_range = int or float (optional)  
satellite_azimuth_range = int or float (optional)  
min_sun_elevation = int or float (optional)  
standard_quality_only = int or float  
min_aoi_coverage = int or float  
search_limit = int or float  
max_scenes = int or float  
product_bundle = str  
output_folder = str  
submit_order = true or false
```
Note: submit_order = true enables actual Planet order submission. This means the user may have their account quota consumed or incur charges.  

The following table (built by Malcolm Smith Robson) summarizes the parameters of the config file and their exact descriptions:  
| Parameter | Description | Example in correct format |
|---|---|---|
| **[Dir]** | **Working directory** | |
| directory | The main working directory in which the input data and resulting outputs are stored. | C:/Documents/WheresMyWater |
| **[Input]** | **Input data** | |
| dem_file | The file path of an existing DEM that the user wishes to use. | DEM/davidson_dem.tif |
| dem_tiles_directory | The directory containing the DEM tiles that will be mosaiced together. | DEM_Tiles |
| **[AOI]** | **Area of interest** | |
| xmin | Minimum X-coordinate of the desired AOI. | 500000 |
| ymin | Minimum Y-coordinate of the desired AOI. | 7000000 |
| xmax | Maximum X-coordinate of the desired AOI. | 510000 |
| ymax | Maximum Y-coordinate of the desired AOI. | 7010000 |
| crs | Coordinate reference system associated with the coordinates provided by the user. | EPSG:32608 |
| **[Watershed]** | **Watershed selection** | |
| input_directory | The directory containing the watershed polygons in GeoPackage format. | Watersheds |
| output_directory | The directory in which the selected watershed polygons will be saved. | Selected_Watersheds |
| **[Hydro]** | **Hydrological processing** | |
| flow_accum_threshold | The minimum number of contributing raster cells required for a cell to be classified as part of a stream. | 10000 |
| **[Planet]** | **Planet imagery** | |
| start_date | The earliest date on which the imagery can have been acquired (YYYY-MM-DD). | 2025-06-01 |
| end_date | The latest date on which the imagery can have been acquired (YYYY-MM-DD). | 2025-08-31 |
| max_cloud_cover | The maximum percentage of cloud cover permitted within an individual image. | 10 |
| max_view_angle | The maximum viewing angle of the satellite when the image was acquired, measured in degrees. | 15 |
| sun_azimuth_range | The minimum and maximum azimuth of the sun when the image was acquired, measured in degrees and separated by a comma. | 90,270 |
| satellite_azimuth_range | The minimum and maximum azimuth of the satellite when the image was acquired, measured in degrees and separated by a comma. | 0,360 |
| min_sun_elevation | The minimum elevation angle of the sun when the image was acquired, measured in degrees. | 20 |
| standard_quality_only | Determines whether the search will only return imagery classified by Planet as standard quality. | true |
| min_aoi_coverage | The minimum percentage of the AOI that must be covered by the footprint of an individual image. | 80 |
| search_limit | The maximum number of scenes that can be returned by the initial imagery search. | 100 |
| max_scenes | The maximum number of scenes that can be selected for the final imagery composite. | 5 |
| product_bundle | The type of imagery and associated data that will be requested from Planet. | analytic_sr_udm2 |
| output_folder | The directory in which the Planet imagery will initially be downloaded. | Planet_Outputs |
| submit_order | Determines whether the script will submit an order to Planet (True) or simply display a preview of the order (False). | False |
| **[Run]** | **Run settings** | |
| run_planet | Determines whether the Planet imagery component of the script will be run. | True |
| run_hydro | Determines whether the hydrological processing component of the script will be run. | True |


### Processing Options  
```
[Run]   
run_planet = true or false  
run_hydro = true or false
``` 
It is possible to download Planet imagery without running any hydrological processing. Watershed identification and selection will still occur.  

## Workflow Description
### Steps
1. **AOI selection and watershed identification**   
The user will define the minimum and maximum coordinates of the AOI, which will create a polygon. Watershed features intersecting the AOI will be selected and saved as individual files. The selected watershed polygons are then combined into one unified watershed boundary using a geometric union. This new unified boundary is used as the “AOI” for the rest of the workflow.
2. **DEM preparation**    
The DEM component supports both individual DEM tiles and pre-existing elevation rasters. When DEM tiles are supplied, they are mosaicked into one raster using Rasterio. The resulting DEM is clipped to the unified watershed boundary. The clipped DEM is saved as:
“clipped_dem.tif”  
*NoData values are assigned a value of -32767.*
3. **Hydrological processing**   
The hydrological component uses GDAL and Whitebox to prepare the DEM and extract surface drainage networks. First, a a modified GeoTIFF with LZW compression and a compatible predictor setting is created. Then the DEM is reprojected into EPSG:3578 (Yukon Albers). Next, an Olympic filter as well as depression filling is effected. Finally, the actual hydrological processing may occur (flow direction & accumulation, and Strahler streams.
4. **Planet imagery download**    
The Planet component searches the Planet Data API for suitable PlanetScope scenes.
The following parameters can be used to filter the images downloaded:  
-Date of image collection  
-Maximum cloud cover  
-AOI intersection  
-Standard-quality permissions  
-Satellite viewing angle  
-Sun azimuth  
-Satellite azimuth  
-Minimum sun elevation  
The selected scenes are used to construct an imagery order containing three processing tools:  
a) Harmonization: Harmonizes imagery to the Sentinel-2 reference sensor.  
b) Clipping: Clips DEM to the AOI.  
c) Compositing: Combines the selected scenes into a composite.  
The order is previewed before any actual submission. If ordering is enabled, the program submits the order and downloads the resulting imagery. The user is also informed of the order’s status. Downloaded TIFF files are filtered to exclude UDM files and empty files.  
5. **Final output organization**    
All file outputs are saved into a directory where they are automatically organized into watershed, hydrological, or imagery files.

## Troubleshooting
**Error:** *“FutureWarning: Neither gdal.UseExceptions() nor gdal.DontUseExceptions() has been explicitly called. In GDAL 4.0, exceptions will be enabled by default.
warnings.warn(”?*     
**Solutions:** This warning is a notice by GDAL that in future versions exceptions will be displayed, but for now the code has not specified if exceptions should be enabled or not. This is not an issue for this script. If you want to enable exceptions you can add gdal.UseExceptions() as a line at the start of the proc_dem() function.  

**Error:** *RaiseValueError: NO Watersheds in the AOI when I have run the code?*    
**Solutions:** Wrong file directory, file directory is empty.  

**Error:** *The resulting stream network does not look right / there are way too many streams. Why is that and what should I do to fix it?*  
**Solutions:**  The most likely reason is that the flow accumulation threshold is set too low. To fix this you should try a higher value (start with a value between 5,000 and 15,000) by changing the “flow_accum_threshold” parameter in the config file.  

**Error:** *Why am I getting an authentication error when attempting to access Planet imagery?*  
**Solutions:** The user should ensure that their API key has been entered correctly and that their Planet account has access to the imagery being requested.  

**Error:** *Why is the script not finding any Planet imagery?*  
**Solutions:** The parameters specified in the configuration file may be too restrictive. We recommend increasing the date range or maximum cloud cover percentage. The user can also remove optional filters by leaving their values blank in the configuration file.   

**Error:** *Why has no imagery been downloaded even though the script has finished running?*  
**Solutions:** The user should ensure that both run_planet and submit_order are set to True in the configuration file. If submit_order is set to False, the script will only preview the order. The user should also check whether any suitable imagery was found.  

## Output Files
The final outputs are organized as follows:  
-Final_Outputs/  
	---Watersheds/  
		------*.gpkg watershed files selected as intersecting the AOI are found here.*  
	---Hydrological_Analysis_Files/  
		------*Flow_accum.tif*  
		------*stream_raster.tif*  
		------*streams.gpkg*  
	---Planet_Imagery/  
		------*All .tif files of the Planet download will be found here*  
## Developers and contact information

Samuel Galazka (DEM clipping and mosaicking) – samgalazka@gmail.com

Stella McTaggart (Hydrological processing) – mctaggartstella@gmail.com

Charles Pianosi (AOI definition & file organization) – chaspianosi@gmail.com

Malcolm Smith Robson (Planet imagery workflow) - Malcolmfc11@gmail.com

## Licence
This project is distributed under the MIT Licence. See the LICENSE file for more information.  

The licence applies to the source code developed for this project. Any third-party datasets and software used by the script remain subject to their respective licensing requirements.  

## Sources used to develop this tool

Sources  
Planet Labs. (n.d.). Planet SDK for Python – Python SDK User Guide. https://planet-sdk-for-python.readthedocs.io/en/stable/python/sdk-guide/  

Planet Labs. (n.d.). Planet SDK for Python – Async SDK User Guide. https://planet-sdk-for-python.readthedocs.io/en/latest/python/async-sdk-guide/  

Python Software Foundation. (n.d.). Asyncio runners. Python documentation. https://docs.python.org/3/library/asyncio-runner.html  

Python Software Foundation. (n.d.). Event loop. Python documentation. https://docs.python.org/3/library/asyncio-eventloop.html  

Python Software Foundation. (n.d.). Threading — Thread-based parallelism. Python documentation. https://docs.python.org/3/library/threading.html  

Planet Labs. (n.d.). Planet SDK for Python – API Reference. https://planet-sdk-for-python.readthedocs.io/en/stable/python/sdk-reference/  

Planet Labs. (n.d.). Data API Reference. https://docs.planet.com/develop/apis/data/reference/  

Planet Labs. (n.d.). Orders API – Tools. https://docs.planet.com/develop/apis/orders/tools/  

Planet Labs. (n.d.). PlanetScope Imagery. https://docs.planet.com/data/imagery/planetscope/  

Whitebox Geospatial Inc. (n.d.). Spatial Hydrology - Whitebox Workflows for Python User Manual. https://www.whiteboxgeo.com/manuals/api/python/spatial-hydrology.html   

Choose a License. (n.d.). MIT License. https://choosealicense.com/licenses/mit/  

Gillies, S. (2021, December 17). The shapely user manual. Shapely Documentation. https://shapely.readthedocs.io/en/stable/manual.html  

Marchaidez, A. (2023, April 8). How to generate a dictionary of files and directories with python. Medium. https://medium.com/@angelomarchaidez/how-to-generate-a-dictionary-of-files-and-directories-with-python-d8a303bfc9f2  

Create Dictionary from Folder. (n.d.). Stack Overflow. https://stackoverflow.com/questions/69540861/create-dictionary-from-folder  

Thakur, A. (n.d.). How to handle exception inside a python for loop? Tutorialspoint.Com. https://www.tutorialspoint.com/article/how-to-handle-exception-inside-a-python-for-loop  

raising ValueError in a for loop. (n.d.). Stack Overflow 
https://stackoverflow.com/questions/73794825/raising-valueerror-in-a-for-loop  

W3 Schools. (2024). Python try except. Www.W3schools.Com. https://www.w3schools.com/python/python_try_except.asp  

Why do we need the “finally:” clause in Python, if we can just write code after the “try:” block? (n.d.). Stack Overflow. Retrieved https://stackoverflow.com/questions/11551996/why-do-we-need-the-finally-clause-in-python-if-we-can-just-write-code-after  

GitHub, Inc. (n.d.). SRTM-30m-DEM-Terrain-Hydrology-Analysis/srtm30_dem_analysis.Ipynb. GitHub. Retrieved December 13, 2026, from https://github.com/AmirhosseinHaddadi/SRTM-30m-DEM-Terrain-Hydrology-Analysis/blob/main/SRTM30_DEM_Analysis.ipynb  

mhweber. (2025, October 31). Clipping rasters with GeoPandas and Rasterio. Gist. https://gist.github.com/mhweber/1af47ef361c3b20184455060945ac61b  

