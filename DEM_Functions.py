# -*- coding: utf-8 -*-
"""
Created on Sat Nov 14 23:34:15 2026

@author: samga
"""

import rasterio as rio
from rasterio.plot import show
from rasterio.merge import merge
import matplotlib.pyplot as plt
import glob
from osgeo import gdal


def mosaic(filepath):
    '''
    
    Parameters
    ----------
    filepath : The fileparth of the DEMs.
    dems : All the DEMs in the file.
    Note that you should ensure all the files in the filepath are DEMs. 

    Returns
    -------
    ouput_path: the output filepath.

    '''
    dems = glob.glob("C:/Users/samga/GEOM4009/Water/DEM Tiles/*.tif")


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
    })

    fig, ax = plt.subplots(1, figsize=(12, 12))
    show(mosaic, cmap='terrain')
    plt.axis('off')
    plt.show()

    output_path = "merged_dem.tif"
    with rio.open(output_path, "w", **out_meta) as dest:
        dest.write(mosaic)
      
    for src in src_files_to_mosaic:
        src.close()
    
    return output_path

def clip_image(file, aoi):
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

    with rio.open(file) as src:
        if boundary.crs != src.crs:
            boundary = boundary.to_crs(src.crs)
    
        out_image, out_transform = mask(src, boundary.geometry, crop=True)
        out_meta = src.meta.copy()

    out_meta.update({"driver": "GTiff","height": out_image.shape[1],"width": out_image.shape[2],"transform": out_transform,})
    
    with rio.open("clipped_dem.tif", "w", **out_meta) as dest:
        dest.write(out_image)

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

    warp_options = gdal.WarpOptions(format="GTiff", dstSRS="EPSG:4326", rpc=True, resampleAlg="bilinear", transformerOptions=[f"RPC_DEM={dem_file}", "RPC_DEM_MISSING_VALUE=0"])

    ds = gdal.Warp(output_image, input_image, options=warp_options)
    ds = None  
    
    return output_image


