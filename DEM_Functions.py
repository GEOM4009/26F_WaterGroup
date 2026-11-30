# -*- coding: utf-8 -*-
"""
Created on Sat Nov 14 23:34:15 2026

@author: samga
"""
import os
import rasterio as rio
from rasterio.merge import merge
from rasterio.mask import mask
import glob
from osgeo import gdal
import geopandas as gpd

project_folder = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
dem_folder = os.path.join(project_folder, "DEM Tiles")
polygon_folder = os.path.join(project_folder, "Polygons")
output_folder = os.path.join(project_folder, "Outputs")
input_image = os.path.join(project_folder, "composite.tif")


def mosaic(filepath, output_folder):
    '''
    
    Parameters
    ----------
    filepath : The fileparth of the DEMs.
    output_folder: The output folder of the mosaicked DEM
    Note that you should ensure all the files in the filepath are DEMs. 

    Returns
    -------
    ouput_path: the output filepath.

    '''
    dems = glob.glob(os.path.join(filepath, "*.tif"))
    
    if not dems:
        raise FileNotFoundError("No DEM files found.")
    
    os.makedirs(output_folder, exist_ok = True)
    
    try:
        src_files_to_mosaic = []
        for file in dems:
            src = rio.open(file)
            src_files_to_mosaic.append(src)
            
        mosaic, output = merge(src_files_to_mosaic)
    
        out_meta = src_files_to_mosaic[0].meta.copy()
        out_meta.update({
            "height": mosaic.shape[1],
            "width": mosaic.shape[2],
            "transform": output,
            "nodata": -32767
        })

    
        output_path = os.path.join(
        output_folder,
        "merged_dem.tif"
    )
        with rio.open(output_path, "w", **out_meta) as dest:
            dest.write(mosaic)
    finally:
        for src in src_files_to_mosaic:
            src.close()
        
    print("Saved:", output_path)
    print("Exists:", os.path.exists(output_path))
    
    return output_path

def clip_image(file, aoi, output_folder):
    '''
    
    Parameters
    ----------
    file : The DEM File.
    aoi : The aoi based on a bounding box or geometry.

    Returns
    -------
    out_image: The clipped output image

    ''' 
    
    boundary = gpd.read_file(aoi)
    
    if boundary.empty:
        raise ValueError("The AOI contains no geometries.")

    with rio.open(file) as src:
        if boundary.crs != src.crs:
            boundary = boundary.to_crs(src.crs)
    
        out_image, out_transform = mask(src, boundary.geometry, crop=True)
        out_meta = src.meta.copy()

    out_meta.update({"driver": "GTiff","height": out_image.shape[1],"width": out_image.shape[2],"transform": out_transform, "nodata": -32767})
    
    os.makedirs(output_folder, exist_ok=True)
    
    output_path = os.path.join(output_folder, "clipped_dem.tif")
    
    with rio.open("clipped_dem.tif", "w", **out_meta) as dest:
        dest.write(out_image)
        
    print(f"File saved to: {output_path}")
        
    return output_path



def orthoimage(dem_file, input_image, output_image):
    '''

    Parameters
    ----------
    dem_file : The input DEM file.
    input_image : The input image file.
    output_image : The output image with DEM data.

    Returns
    -------
    output_image: The output image basecd on the dem file and the input image.

    '''
    gdal.UseExceptions()

    warp_options = gdal.WarpOptions(format="GTiff", dstSRS="EPSG:4326", resampleAlg="bilinear")

    ds = gdal.Warp(output_image, input_image, options=warp_options)
    if ds is None:
        raise RuntimeError("GDAL failed to create the output image.")
    ds = None  
    
    print(f"Orthorectified image saved to: {output_image}")
    
    
    return output_image

def main():
    # Create output folder if it does not exist
    os.makedirs(output_folder, exist_ok=True)
    
    # Generate DEM mosaic
    merged_dem = mosaic(dem_folder, output_folder)
    
    # Find watershed GeoPackages
    watersheds = glob.glob(os.path.join(polygon_folder, "*.gpkg"))
    
    if not watersheds:
        raise FileNotFoundError("No watershed files found.")
    
    # Select an individual watershed
    aoi = watersheds[0]
    
    print("Selected watershed:", aoi)
    
    # Clip mosaic using watershed polygon
    clipped_dem = clip_image(merged_dem, aoi, output_folder)
    
    # Orthorectify satellite image
    ortho_output = os.path.join(output_folder, "orthorectified.tif")
    
    input_image = "C:/Users/samga/GEOM4009/Water/composite.tif"
    
    orthoimage(
        clipped_dem,
        input_image,
        ortho_output
    )

if __name__ == '__main__':
    main()






