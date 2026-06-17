<%@ page contentType="text/html;charset=UTF-8" language="java" %>
<%@ taglib uri="http://struts.apache.org/tags-html" prefix="html" %>
<%@ taglib uri="http://struts.apache.org/tags-bean" prefix="bean" %>
<%@ taglib uri="http://struts.apache.org/tags-logic" prefix="logic" %>
<html>
<head><title>Dashboard</title></head>
<body>
<h1>Welcome <bean:write name="loginForm" property="username"/></h1>
<logic:iterate id="item" name="items">
  <p><bean:write name="item" property="name"/></p>
</logic:iterate>
<%-- KNOWN GAP: nested tags not supported --%>
</body>
</html>
