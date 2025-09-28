import streamlit as st
import fitz  # PyMuPDF
import io
import zipfile
from pathlib import Path
import tempfile
import os
from typing import Tuple, List

# Configure the page
st.set_page_config(
    page_title="PDF Whitespace Trimmer",
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="expanded"
)

def get_text_bbox(page) -> Tuple[float, float, float, float]:
    """Get bounding box based on text content only - more reliable"""
    text_dict = page.get_text("dict")
    
    min_x, min_y = float("inf"), float("inf")
    max_x, max_y = float("-inf"), float("-inf")
    
    for block in text_dict["blocks"]:
        if "lines" in block:  # Text block
            for line in block["lines"]:
                for span in line["spans"]:
                    bbox = span["bbox"]
                    min_x = min(min_x, bbox[0])
                    min_y = min(min_y, bbox[1])
                    max_x = max(max_x, bbox[2])
                    max_y = max(max_y, bbox[3])
    
    # If no text found, use full page
    if min_x == float("inf"):
        return (0, 0, page.rect.width, page.rect.height)
    
    return (min_x, min_y, max_x, max_y)

def trim_pdf_whitespace(pdf_bytes: bytes, margin: float = 36, filename: str = "document.pdf") -> Tuple[bytes, dict]:
    """
    Trim white space from a PDF file using text-based detection
    Returns (trimmed_pdf_bytes, processing_info)
    """
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        processing_info = {
            "filename": filename,
            "pages": len(doc),
            "original_size": len(pdf_bytes),
            "pages_cropped": 0,
            "space_saved_percent": 0,
            "details": []
        }
        
        total_original_area = 0
        total_new_area = 0
        
        for page_num in range(len(doc)):
            page = doc[page_num]
            
            # Get text-based content bounds
            content_bbox = get_text_bbox(page)
            
            # Add margin around content
            x0 = max(0, content_bbox[0] - margin)
            y0 = max(0, content_bbox[1] - margin)
            x1 = min(page.rect.width, content_bbox[2] + margin)
            y1 = min(page.rect.height, content_bbox[3] + margin)
            
            # Calculate space savings
            original_area = page.rect.width * page.rect.height
            new_area = (x1 - x0) * (y1 - y0)
            space_saving = (original_area - new_area) / original_area
            
            total_original_area += original_area
            
            page_info = {
                "page": page_num + 1,
                "original_size": f"{page.rect.width:.0f} x {page.rect.height:.0f}",
                "cropped_size": f"{x1-x0:.0f} x {y1-y0:.0f}",
                "space_saved": f"{space_saving:.1%}",
                "cropped": False
            }
            
            # Only crop if there would be significant space savings
            if space_saving > 0.1:  # Only crop if saving more than 10%
                crop_rect = fitz.Rect(x0, y0, x1, y1)
                page.set_cropbox(crop_rect)
                processing_info["pages_cropped"] += 1
                page_info["cropped"] = True
                total_new_area += new_area
            else:
                total_new_area += original_area
            
            processing_info["details"].append(page_info)
        
        # Calculate overall space savings
        if total_original_area > 0:
            processing_info["space_saved_percent"] = ((total_original_area - total_new_area) / total_original_area) * 100
        
        # Save to bytes
        output_buffer = io.BytesIO()
        doc.save(output_buffer)
        doc.close()
        
        trimmed_bytes = output_buffer.getvalue()
        processing_info["final_size"] = len(trimmed_bytes)
        
        return trimmed_bytes, processing_info
        
    except Exception as e:
        st.error(f"Error processing {filename}: {str(e)}")
        return None, None

def create_download_filename(original_name: str, suffix: str = "_trimmed") -> str:
    """Create a new filename with suffix"""
    path = Path(original_name)
    return f"{path.stem}{suffix}{path.suffix}"

def main():
    st.title("📄 PDF Whitespace Trimmer")
    st.markdown("Remove excessive whitespace from your PDFs for cleaner, more professional documents.")
    
    # Sidebar configuration
    st.sidebar.header("⚙️ Settings")
    
    margin_inches = st.sidebar.slider(
        "Margin around content (inches)",
        min_value=0.1,
        max_value=1.0,
        value=0.5,
        step=0.1,
        help="Space to keep around the actual content"
    )
    margin_points = margin_inches * 72  # Convert to points
    
    suffix = st.sidebar.text_input(
        "Output filename suffix",
        value="_trimmed",
        help="Added to the end of original filename"
    )
    
    # File upload
    st.header("📤 Upload PDFs")
    uploaded_files = st.file_uploader(
        "Choose PDF files",
        type=['pdf'],
        accept_multiple_files=True,
        help="Upload one or more PDF files to trim whitespace"
    )
    
    if uploaded_files:
        st.header("🔄 Processing")
        
        # Process files
        processed_files = []
        processing_results = []
        
        # Progress bar
        progress_bar = st.progress(0)
        status_text = st.empty()
        
        for i, uploaded_file in enumerate(uploaded_files):
            status_text.text(f"Processing {uploaded_file.name}...")
            
            # Read file bytes
            pdf_bytes = uploaded_file.read()
            
            # Process the PDF
            trimmed_bytes, info = trim_pdf_whitespace(
                pdf_bytes, 
                margin_points, 
                uploaded_file.name
            )
            
            if trimmed_bytes and info:
                processed_files.append({
                    'original_name': uploaded_file.name,
                    'download_name': create_download_filename(uploaded_file.name, suffix),
                    'data': trimmed_bytes,
                    'info': info
                })
                processing_results.append(info)
            
            # Update progress
            progress_bar.progress((i + 1) / len(uploaded_files))
        
        status_text.text("✅ Processing complete!")
        
        if processed_files:
            # Results summary
            st.header("📊 Results Summary")
            
            col1, col2, col3, col4 = st.columns(4)
            
            with col1:
                st.metric("Files Processed", len(processed_files))
            
            with col2:
                total_pages_cropped = sum(info["pages_cropped"] for info in processing_results)
                st.metric("Pages Cropped", total_pages_cropped)
            
            with col3:
                avg_space_saved = sum(info["space_saved_percent"] for info in processing_results) / len(processing_results)
                st.metric("Avg Space Saved", f"{avg_space_saved:.1f}%")
            
            with col4:
                total_original_size = sum(info["original_size"] for info in processing_results)
                total_final_size = sum(info["final_size"] for info in processing_results)
                size_reduction = ((total_original_size - total_final_size) / total_original_size) * 100
                st.metric("File Size Reduction", f"{size_reduction:.1f}%")
            
            # Detailed results
            st.header("📋 Detailed Results")
            
            for result in processing_results:
                with st.expander(f"📄 {result['filename']} - {result['pages_cropped']}/{result['pages']} pages cropped"):
                    
                    # File-level info
                    col1, col2, col3 = st.columns(3)
                    with col1:
                        st.write(f"**Pages:** {result['pages']}")
                    with col2:
                        st.write(f"**Pages Cropped:** {result['pages_cropped']}")
                    with col3:
                        st.write(f"**Space Saved:** {result['space_saved_percent']:.1f}%")
                    
                    # Page-by-page details
                    if st.checkbox(f"Show page details for {result['filename']}", key=f"details_{result['filename']}"):
                        import pandas as pd
                        df = pd.DataFrame(result['details'])
                        st.dataframe(df, use_container_width=True)
            
            # Download options
            st.header("📥 Download")
            
            # Individual file downloads
            st.subheader("Individual Files")
            for file_info in processed_files:
                col1, col2 = st.columns([3, 1])
                with col1:
                    st.write(f"📄 {file_info['download_name']}")
                with col2:
                    st.download_button(
                        label="Download",
                        data=file_info['data'],
                        file_name=file_info['download_name'],
                        mime="application/pdf",
                        key=f"download_{file_info['original_name']}"
                    )
            
            # Zip download for multiple files
            if len(processed_files) > 1:
                st.subheader("Download All as Zip")
                
                # Create zip file
                zip_buffer = io.BytesIO()
                with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
                    for file_info in processed_files:
                        zip_file.writestr(file_info['download_name'], file_info['data'])
                
                zip_buffer.seek(0)
                
                st.download_button(
                    label="📦 Download All as ZIP",
                    data=zip_buffer.getvalue(),
                    file_name="trimmed_pdfs.zip",
                    mime="application/zip"
                )
    
    else:
        # Instructions when no files uploaded
        st.info("👆 Upload PDF files above to get started!")
        
        st.header("ℹ️ How it works")
        col1, col2 = st.columns(2)
        
        with col1:
            st.markdown("""
            **This tool will:**
            - Detect the actual content boundaries in your PDFs
            - Remove excessive whitespace around the content
            - Preserve a configurable margin for readability
            - Only crop pages where significant space can be saved (>10%)
            """)
        
        with col2:
            st.markdown("""
            **Perfect for:**
            - Academic documents and reports
            - Grade distribution reports
            - Review materials
            - Any PDF with large margins or whitespace
            """)
        
        st.header("🔧 Tips")
        st.markdown("""
        - **Margin size**: 0.5 inches works well for most documents
        - **Multiple files**: Upload several files at once for batch processing
        - **File size**: Works with files up to Streamlit's upload limit
        - **Privacy**: All processing happens in your browser session
        """)

if __name__ == "__main__":
    main()
