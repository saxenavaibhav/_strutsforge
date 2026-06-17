<%@ page contentType="text/html;charset=UTF-8" language="java" %>
<%@ taglib uri="http://struts.apache.org/tags-html" prefix="html" %>
<%@ taglib uri="http://struts.apache.org/tags-bean" prefix="bean" %>
<%@ taglib uri="http://struts.apache.org/tags-logic" prefix="logic" %>
<html>
<head><title>Login</title></head>
<body>
<html:form action="/login">
  <html:text property="username"/>
  <html:password property="password"/>
  <html:errors property="username"/>
  <html:submit value="Login"/>
</html:form>
<%-- STRUTSFORGE-GAP: logic:forward is unmappable --%>
<logic:forward name="success"/>
<bean:write name="loginForm" property="username"/>
</body>
</html>
