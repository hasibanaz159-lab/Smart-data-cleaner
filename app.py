import streamlit as st
import pandas as pd
import numpy as np
import re
from io import BytesIO

st.set_page_config(page_title="Smart Data Cleaner", page_icon="🧹", layout="wide")
st.title("🧹 Smart Data Error Detector & Cleaner")
st.write("Upload a CSV or Excel file to find common data-quality problems, review them, and download a cleaned copy.")
st.info("This version detects common issues. Meaning-based errors need rules or context from the user; suspicious values are flagged for review, not silently changed.")

file = st.file_uploader("Upload CSV or Excel", type=["csv", "xlsx", "xls"])

def read_data(f):
    return pd.read_csv(f) if f.name.lower().endswith(".csv") else pd.read_excel(f)

def detect(df):
    issues = []
    for col in df.columns:
        s = df[col]
        name = str(col).lower()
        sample = s.dropna().astype(str).head(30)
        email_col = "email" in name or (len(sample) and sample.str.contains("@", regex=False).mean() > .5)
        phone_col = any(x in name for x in ["phone", "mobile", "contact", "telephone"])
        date_col = any(x in name for x in ["date", "time", "dob", "birth"])
        for idx, val in s.items():
            row = int(idx) + 2 if isinstance(idx, (int, np.integer)) else str(idx)
            if pd.isna(val):
                issues.append([row, col, "", "Missing value", "Fill it if required; otherwise leave blank."])
                continue
            if isinstance(val, str) and val != val.strip():
                issues.append([row, col, val, "Extra spaces", "Trim spaces at the beginning/end."])
            if email_col and not re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", str(val).strip()):
                issues.append([row, col, val, "Possible invalid email", "Check the email spelling and format."])
            if phone_col:
                digits = re.sub(r"\D", "", str(val))
                if not 7 <= len(digits) <= 15:
                    issues.append([row, col, val, "Possible invalid phone", "Check country code and number length."])
            if date_col and pd.isna(pd.to_datetime(val, errors="coerce", dayfirst=True)):
                issues.append([row, col, val, "Unrecognized date", "Use a valid date such as YYYY-MM-DD."])
            if pd.api.types.is_numeric_dtype(s):
                try:
                    if float(val) < 0:
                        issues.append([row, col, val, "Negative number (review)", "Confirm whether negative values are allowed."])
                except Exception:
                    pass

    for idx in df.index[df.duplicated(keep="first")]:
        row = int(idx) + 2 if isinstance(idx, (int, np.integer)) else str(idx)
        issues.append([row, "ALL COLUMNS", "Duplicate row", "Duplicate record", "Check whether this repeated row should be removed."])

    for col in df.select_dtypes(include="number").columns:
        vals = df[col].dropna()
        if len(vals) >= 5:
            q1, q3 = vals.quantile([.25, .75])
            iqr = q3 - q1
            if iqr:
                lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
                for idx, val in df[col].items():
                    if pd.notna(val) and (val < lo or val > hi):
                        row = int(idx) + 2 if isinstance(idx, (int, np.integer)) else str(idx)
                        issues.append([row, col, val, "Unusual numeric value (review)", "Verify this value; it may be valid."])
    return pd.DataFrame(issues, columns=["Row", "Column", "Value", "Problem", "Suggested action"])

def excel_bytes(df):
    out = BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Cleaned_Data")
    return out.getvalue()

if file:
    try:
        data = read_data(file)
        st.success(f"Loaded {len(data)} rows and {len(data.columns)} columns.")
        st.subheader("Dataset preview")
        st.dataframe(data.head(20), use_container_width=True)

        report = detect(data)
        st.subheader("Error report")
        a, b, c = st.columns(3)
        a.metric("Rows", len(data))
        b.metric("Columns", len(data.columns))
        c.metric("Issues found", len(report))
        if report.empty:
            st.success("No common issues detected.")
        else:
            st.dataframe(report, use_container_width=True)
            st.download_button("Download error report CSV", report.to_csv(index=False).encode("utf-8-sig"),
                               "error_report.csv", "text/csv")

        st.subheader("Clean dataset")
        cleaned = data.copy()
        trim = st.checkbox("Trim extra spaces in text columns", value=True)
        if trim:
            for col in cleaned.select_dtypes(include="object").columns:
                cleaned[col] = cleaned[col].map(lambda x: x.strip() if isinstance(x, str) else x)
        dedupe = st.checkbox("Remove exact duplicate rows", value=False)
        if dedupe:
            cleaned = cleaned.drop_duplicates()
        st.caption("Other values are not automatically guessed or deleted. Review the report before correcting them.")
        st.dataframe(cleaned.head(20), use_container_width=True)
        x, y = st.columns(2)
        x.download_button("Download cleaned CSV", cleaned.to_csv(index=False).encode("utf-8-sig"),
                          "cleaned_dataset.csv", "text/csv", use_container_width=True)
        y.download_button("Download cleaned Excel", excel_bytes(cleaned), "cleaned_dataset.xlsx",
                          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                          use_container_width=True)
    except Exception as err:
        st.error(f"Could not read this file: {err}")
else:
    st.markdown("### Steps")
    st.markdown("1. Upload a CSV or Excel file.\\n2. Review each detected issue.\\n3. Select safe cleaning options.\\n4. Download the report and cleaned file.")
